"""Bounded desktop goal controller. Only the initial request goes to a model."""
from dataclasses import dataclass, field
import time

import auth
import permissions
import security_audit as audit
import window_control as windows
from privacy import sensitive


class Blocked(Exception):
    """A known condition prevents safe progress."""


def propose(goal, apps):
    from local_provider import LocalProvider

    instructions = f"""Translate a desktop goal into a JSON array of required final conditions.
Use only /open APP, /maximize APP, /minimize APP, /restore APP or /switch APP.
Allowed APP keys: {', '.join(apps)}.
/open means a window should exist. Include it only for an explicit launch request.
/switch means the app should have focus. Only one app may have focus.
Never add actions. If any part is unsupported, unclear or conflicting, return [].
Maximize Edge and minimize Word => ["/maximize edge","/minimize word"]
Open Notepad and maximize it => ["/open notepad","/maximize notepad"]
Focus Chrome => ["/switch chrome"]"""
    return LocalProvider().propose_steps(instructions, goal)


def conditions(raw, apps):
    required = []
    states = {}
    focus = set()
    for line in raw:
        action, _, key = line.partition(" ")
        if action not in {*windows.STATES, "/open", "/switch"} or key not in apps:
            raise ValueError
        if action in windows.STATES:
            if key in states and states[key] != action:
                raise ValueError
            states[key] = action
        if action == "/switch":
            focus.add(key)
        if (action, key) not in required:
            required.append((action, key))
    if len(focus) > 1 or any(states.get(key) == "/minimize" for key in focus):
        raise ValueError
    # Establish existence before changing placement. Apply focus last.
    return sorted(required, key=lambda item: {"/open": 0, "/switch": 2}.get(item[0], 1))


@dataclass
class GoalRun:
    required: list
    bound: dict = field(default_factory=dict)
    attempted: set = field(default_factory=set)

    def decide(self, available):
        pending = []
        for action, key in self.required:
            matches = [w for w in available if w.key == key]
            if len(matches) > 1:
                raise Blocked(f"Multiple {key} windows. Choose one with /windows and /plan.")
            if not matches:
                if key in self.bound:
                    raise Blocked(f"The selected {key} window disappeared.")
                if ("/open", key) not in self.required:
                    raise Blocked(f"No {key} window. Include an explicit open request if needed.")
                if action == "/open":
                    pending.append((action, key))
                continue
            window = matches[0]
            if self.bound.setdefault(key, window) != window:
                raise Blocked(f"The selected {key} window changed.")
            if action == "/open":
                continue
            if action == "/switch":
                satisfied = windows.win32gui.GetForegroundWindow() == window.hwnd
            else:
                satisfied = windows.state(window.hwnd) == windows.STATES[action][0]
            if not satisfied:
                pending.append((action, key))
        if self.attempted.intersection(pending):
            raise Blocked("A requested state was not verified. No action was repeated.")
        return pending[0] if pending else None


def run(goal, *, apps, decode, active, scan, dispatch):
    def stop(reason, outcome="blocked"):
        audit.record("goal", outcome, "/goal")
        return "Goal stopped. " + reason

    def check():
        if not active() or permissions.WINDOWS.get("/windows") is not permissions.Decision.ALLOW:
            raise Blocked("Window observation requires an authenticated terminal and window access.")

    try:
        check()
        if (not goal.isprintable() or len(goal) > 800 or sensitive(goal)
                or not permissions.route_allowed("local")):
            return stop("Use a non-sensitive goal of up to 800 characters with local AI enabled.")
        response = propose(goal, apps)
        check()
        try:
            required = conditions(decode(response, goal), apps)
        except (ValueError, RecursionError):
            return stop("Use compatible window goals only. For other actions use /ai-plan.", "invalid")
        agent = GoalRun(required)

        def guard():
            check()
            for action, key in required:
                if (permissions.DESKTOP.get(key) is not permissions.Decision.CONFIRM
                        or (action != "/open" and permissions.WINDOWS.get(action) is not permissions.Decision.CONFIRM)):
                    raise Blocked("A required desktop permission is unavailable.")

        guard()
        preview = "\n".join(f"{action} {key}" for action, key in required)
        reply = auth.terminal_input(
            f"Requested goal: {goal}\nProposed final conditions\n{preview}\n"
            "Observe windows and request approval for unmet conditions? [y/N] ")
        if not permissions.confirmed(reply):
            return stop("Cancelled before observation.", "cancelled")
        audit.record("goal", "allowed", "/goal")
        while True:
            guard()
            step = agent.decide(scan())
            guard()
            if step is None:
                audit.record("goal", "success", "/goal")
                return (f"Verified {len(required)} window conditions. "
                        f"Actions executed: {len(agent.attempted)}.\n{preview}")
            if len(agent.attempted) >= 8:
                return stop("Action limit reached.", "limited")
            action, key = step
            agent.attempted.add(step)
            target = key if action == "/open" else agent.bound[key].code
            print(f"Unmet condition: {action} {key}")
            if not dispatch(action, target):
                return stop("Action declined or unsuccessful. Check the desktop.", "unconfirmed")
            if action == "/open":
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    guard()
                    if any(w.key == key for w in scan()):
                        break
                    time.sleep(0.2)
    except Blocked as error:
        return stop(str(error))
    except auth.Locked:
        audit.record("goal", "cancelled", "/goal")
        raise
    except (EOFError, KeyboardInterrupt):
        return stop("Interrupted. Check the desktop.", "cancelled")
    except Exception:
        return stop("Check local Ollama and window availability. No automatic retry.", "failed")
