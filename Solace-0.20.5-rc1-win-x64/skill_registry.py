"""Terminal-only declarative skills. Manifests select host-provided reports."""
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time

import auth
import skill_history
from evidence import suspicious
from job_context import current_job
from local_provider import LocalProvider
import permissions
from privacy import sensitive
import recovery
import security_audit as audit
from session_cache import CURRENT
from skill_performance import SkillPerformance

ROOT = Path(__file__).resolve().parent / "plugins"
USAGE = ("Use /plugins list, show <id>, enable <id>, disable <id>, /skill <id> or /skill auto <request>.\n"
         "Versions: /plugins history <id>, backup <id> or rollback <id> <revision>.\n"
         "Performance: /plugins stats, clear-stats or adaptive on|off.\n"
         "Combine reports: /skill chain <id> <id> ...\n"
         "Manage skills: /plugins create <id> <reports>, edit <id> <reports> or delete <id>.")
BUNDLED = frozenset({"health", "workload"})
NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")
ACTION_REQUEST = re.compile(
    r"\b(?:cancel|delete|remove|clear|purge|disable|enable|stop|restart|reset|modify|"
    r"edit|change|create|reschedule|pause|resume|kill|forget|revoke|grant)\b", re.I)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate field")
    return obj


def _valid_reports(reports, limit=4):
    return (isinstance(reports, list) and 1 <= len(reports) <= limit
            and all(isinstance(r, str) and r in permissions.PLUGIN_REPORTS for r in reports)
            and len(set(reports)) == len(reports))


def _plans(enabled, wanted, limit=3):
    """Keep a bounded number of shortest alternatives per report set (at most 64 sets)."""
    required = frozenset(wanted)
    best = {frozenset(): [()]}
    for name, reports in sorted(enabled.items()):
        if required.isdisjoint(reports):
            continue
        for covered, paths in list(best.items()):
            more = covered.union(reports)
            if more == covered:
                continue
            choices = [path + (name,) for path in paths]
            prior = best.get(more)
            if not prior or len(choices[0]) < len(prior[0]):
                best[more] = choices
            elif len(choices[0]) == len(prior[0]):
                best[more] = (prior + choices)[:limit]
    ranked = sorted((len(path), len(covered), path)
                    for covered, paths in best.items() if required <= covered for path in paths)
    return [path for n, count, path in ranked if (n, count) == ranked[0][:2]][:limit]


def _decode(raw):
    try:
        if not isinstance(raw, bytes) or len(raw) > 4096:
            return None
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
        if (not isinstance(data, dict) or set(data) != {"version", "reports"}
                or type(data["version"]) is not int or data["version"] != 1):
            return None
        reports = data["reports"]
        if not _valid_reports(reports):
            return None
        return tuple(reports)
    except (ValueError, RecursionError):
        return None


def _snapshot(name):
    if not NAME.fullmatch(name) or os.path.isreserved(name):
        return None
    try:
        permissions.check_workspace(ROOT)
        path = ROOT / (name + ".json")
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 4096
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            return None
        with path.open("rb") as source:
            raw = source.read(4097)
        reports = _decode(raw)
        if reports is None:
            return None
        return tuple(reports), raw, info.st_ino, info.st_mtime_ns
    except (OSError, ValueError, RecursionError):
        return None


def _manifest(name):
    snapshot = _snapshot(name)
    return snapshot[0] if snapshot else None


def _commit(name, action, raw, before):
    permissions.check_workspace(ROOT)
    path = ROOT / (name + ".json")
    if action == "delete":
        if _snapshot(name) != before:
            raise ValueError
        path.unlink()
        return
    staged = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=ROOT, delete=False) as file:
            staged = Path(file.name)
            file.write(raw)
        if action == "create":
            # Windows rename fails if another creator claimed the same name.
            if os.name == "nt":
                staged.rename(path)
            else:
                os.link(staged, path)
        else:
            if _snapshot(name) != before:
                raise ValueError
            staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


class Registry:
    def __init__(self, tasks):
        self.tasks = tasks
        self.enabled = {}
        self.performance = SkillPerformance()

    def clear(self):
        self.enabled.clear()
        self.performance = SkillPerformance()

    def catalog(self):
        try:
            permissions.check_workspace(ROOT)
            names = sorted(p.stem for p in ROOT.glob("*.json") if NAME.fullmatch(p.stem))
        except OSError:
            self.clear()
            return "Plugin folder unavailable."
        for missing in self.enabled.keys() - set(names):
            del self.enabled[missing]
        lines = []
        for name in names:
            reports = _manifest(name)
            if self.enabled.get(name) != reports:
                self.enabled.pop(name, None)
            state = "enabled" if name in self.enabled else "disabled"
            lines.append(f"{name} | {state} | " + (", ".join(reports) if reports else "invalid manifest"))
        return "\n".join(lines) or "No plugins found."

    def command(self, command, argument):
        if current_job.get() is not None or not auth.session_active():
            return "Plugin access denied."
        if command == "/plugins":
            if argument == "stats":
                return self.performance.describe()
            if argument == "clear-stats":
                self.performance.samples.clear()
                return "Skill statistics cleared."
            if argument in {"adaptive on", "adaptive off"}:
                self.performance.adaptive = argument == "adaptive on"
                return f"Adaptive routing {argument.split()[1]} for this session."
        if command == "/plugins" and argument == "list":
            return self.catalog()
        if command == "/skill" and argument.startswith("auto "):
            return self._route(argument[5:].strip())
        if command == "/skill" and argument.startswith("chain "):
            names = argument.split()[1:]
            if (not 2 <= len(names) <= len(permissions.PLUGIN_REPORTS)
                    or len(set(names)) != len(names) or not all(NAME.fullmatch(n) for n in names)):
                return USAGE
            return self._confirm_plan(names)
        if command == "/skill":
            action, name = "run", argument
        elif command == "/plugins":
            action, _, name = argument.partition(" ")
            if action in {"create", "edit", "delete", "backup", "history", "rollback"}:
                return self._manage(action, name)
            if action not in {"enable", "disable", "show"}:
                return USAGE
        else:
            return USAGE
        if not NAME.fullmatch(name):
            return USAGE
        if action == "disable":
            self.enabled.pop(name, None)
            return f"Disabled {name}."
        reports = _manifest(name)
        if not reports:
            self.enabled.pop(name, None)
            return "Missing or invalid plugin. Check /plugins list."
        if self.enabled.get(name) != reports:
            self.enabled.pop(name, None)
        if action == "show":
            return f"{name} | version 1 | " + ", ".join(reports)
        if action == "enable":
            self.enabled[name] = reports
            return f"Enabled {name} for this session. Reports: " + ", ".join(reports)
        if name not in self.enabled:
            return "Plugin disabled or changed. Review /plugins list before enabling."
        return self._run({name: reports})

    def _route(self, request):
        if (not request or len(request) > 400 or not request.isprintable()
                or sensitive(request) or suspicious(request)):
            return "Use a short, non-sensitive question about local reports."
        if ACTION_REQUEST.search(request):
            return "Skill routing is read-only. Ask for a status report."
        for name, reports in tuple(self.enabled.items()):
            if _manifest(name) != reports:
                del self.enabled[name]
        if not self.enabled:
            return "Enable a skill first. See /plugins list."
        if not permissions.route_allowed("local"):
            return "Local skill routing denied."
        try:
            wanted = LocalProvider().skill_reports(request)
        except Exception:
            audit.record("tool.execution", "failed", "/skill")
            return "Local skill routing unavailable. Use /skill <id>."
        if not auth.session_active():
            raise auth.Locked()
        if not _valid_reports(wanted, len(permissions.PLUGIN_REPORTS)):
            return "No clear report match. Use /plugins list."
        # A fourth match signals that the preview is incomplete. Never rank a subset.
        matches = _plans(self.enabled, wanted, limit=4)
        if not matches:
            return "No enabled combination covers " + ", ".join(wanted) + ". See /plugins list."
        if len(matches) > 1:
            preferred = self.performance.choose(matches, self.enabled)
            if preferred:
                return self._confirm_plan(*preferred)
            matches = matches[:3]
            if len(matches[0]) == 1:
                return "Choose directly with /skill <id>. Matching skills: " + ", ".join(p[0] for p in matches)
            return "Choose a matching chain:\n" + "\n".join("/skill chain " + " ".join(p) for p in matches)
        return self._confirm_plan(matches[0])

    def _confirm_plan(self, names, reason=""):
        plan = {}
        for name in names:
            reports = self.enabled.get(name)
            if not reports or _manifest(name) != reports:
                self.enabled.pop(name, None)
                return "Skill disabled or changed. Review /plugins list before enabling."
            plan[name] = reports
        reports = tuple(dict.fromkeys(r for group in plan.values() for r in group))
        try:
            reply = auth.terminal_input(
                (f"Adaptive suggestion: {reason}.\n" if reason else "") +
                f"Skills: {' -> '.join(names)}\nAll reports: {', '.join(reports)}\nRun once? [y/N] ")
        except (KeyboardInterrupt, EOFError):
            reply = ""
        if not permissions.confirmed(reply) or not auth.session_active():
            audit.record("tool.permission", "cancelled", "/skill")
            return "Skill cancelled."
        for name, expected in plan.items():
            if self.enabled.get(name) != expected or _manifest(name) != expected:
                self.enabled.pop(name, None)
                return "Skill changed. Review /plugins list before enabling."
        return self._run(plan)

    def _manage(self, action, argument):
        parts = argument.split()
        if not parts or not NAME.fullmatch(parts[0]) or os.path.isreserved(parts[0]):
            return USAGE
        name, *reports = parts
        if name in BUNDLED:
            return "Bundled skills are protected."
        raw = None
        if action in {"history", "rollback"}:
            try:
                rows = skill_history.history(name)
            except Exception:
                return "Skill history unavailable. Check the encrypted vault."
            if action == "history":
                if reports:
                    return USAGE
                lines = []
                for number, date, content in rows:
                    decoded = _decode(content)
                    label = ", ".join(decoded) if decoded else "invalid or unsupported"
                    lines.append(f"{number} | {date} UTC | {label}")
                return "\n".join(lines) or "No saved revisions for this skill."
            if len(reports) != 1:
                return USAGE
            revision = reports[0]
            raw = next((content for number, _, content in rows if str(number) == revision), None)
            restored = _decode(raw)
            if not restored:
                return "Unknown or unsupported revision. Check /plugins history <id>."
            reports = list(restored)
        if permissions.PLUGIN_WRITE is not permissions.Decision.CONFIRM:
            return "Plugin file changes denied."
        if action in {"delete", "backup"}:
            if reports:
                return USAGE
        elif not _valid_reports(reports):
            return "Choose 1 to 4 distinct reports from " + ", ".join(sorted(permissions.PLUGIN_REPORTS))
        before = _snapshot(name)
        creating = action == "create" or (action == "rollback" and before is None)
        if creating:
            if before or os.path.lexists(ROOT / (name + ".json")):
                return "Name already in use. Choose a different skill ID."
        elif not before:
            return "Missing or invalid custom skill."
        verb = f"Restore revision {revision} to" if action == "rollback" else action.capitalize()
        preview = [f"{verb} plugins/{name}.json?", "Keep up to 20 revisions in encrypted history."]
        if before:
            preview.append("Current reports: " + ", ".join(before[0]))
        if reports:
            preview.append("New reports: " + ", ".join(reports))
        try:
            reply = auth.terminal_input("\n".join(preview) + "\nAllow once? [y/N] ")
        except (EOFError, KeyboardInterrupt):
            reply = ""
        if (not permissions.confirmed(reply) or not auth.session_active()
                or permissions.PLUGIN_WRITE is not permissions.Decision.CONFIRM
                or (reports and not _valid_reports(reports))):
            audit.record("tool.permission", "cancelled", "/plugins")
            return "Skill change cancelled."
        if before:
            if _snapshot(name) != before:
                return "Skill change failed. File changed during approval."
            try:
                number = skill_history.save(name, before[1])
            except Exception:
                audit.record("tool.execution", "failed", "/plugins")
                return "Backup failed. Skill file unchanged."
            if action == "backup":
                audit.record("tool.execution", "success", "/plugins")
                return f"Backed up {name} at revision {number}."
        if raw is None:
            raw = (json.dumps({"version": 1, "reports": reports}, indent=2) + "\n").encode()
        try:
            _commit(name, "create" if creating else action, raw, before)
        except (OSError, ValueError):
            audit.record("tool.execution", "failed", "/plugins")
            return "Skill change failed. Check the folder and review /plugins list."
        self.enabled.pop(name, None)
        self.performance.forget(name)
        if action == "delete":
            audit.record("tool.execution", "removed", "/plugins")
            return f"Deleted {name}. Restore with /plugins rollback {name} {number}."
        try:
            number = skill_history.save(name, raw)
        except Exception:
            audit.record("tool.execution", "failed", "/plugins")
            return f"Saved {name}, but history update failed. Retry /plugins backup {name}."
        audit.record("tool.execution", "success", "/plugins")
        return f"Saved {name} at revision {number}. Use /plugins enable {name} before running it."

    def _run(self, plan):
        reports = tuple(dict.fromkeys(r for group in plan.values() for r in group))
        handlers = {
            "/tasks": lambda: self.tasks.command("/tasks", ""),
            "/schedules": lambda: self.tasks.command("/schedules", ""),
            "/resources": self.tasks.resource_report,
            "/cache": lambda: CURRENT.get().report(),
            "/recovery": recovery.report,
            "/permissions": permissions.describe,
        }
        if any(r not in handlers or permissions.authorize_command(r, "") for r in reports):
            audit.record("tool.execution", "denied", "/skill")
            return "Plugin report denied."
        key = tuple(plan.items())
        elapsed = 0.0
        try:
            sections = []
            for report in reports:
                if not auth.session_active():
                    raise auth.Locked()
                start = time.perf_counter()
                try:
                    sections.append(f"[{report}]\n{handlers[report]()}")
                finally:
                    elapsed += time.perf_counter() - start
            if not auth.session_active():
                raise auth.Locked()
        except auth.Locked:
            raise
        except Exception:
            audit.record("tool.execution", "failed", "/skill")
            self.performance.record(key, elapsed, False)
            return "Plugin report unavailable."
        self.performance.record(key, elapsed, True)
        audit.record("tool.execution", "success", "/skill")
        return "\n\n".join(sections)
