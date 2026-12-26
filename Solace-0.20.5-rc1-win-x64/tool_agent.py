"""Supervised tool selection. The model names tools but never supplies arguments."""
import json
import re

import auth
import agent_context
import permissions
import security_audit as audit
from evidence import suspicious
from privacy import sensitive

USAGE = "Use /agent <request> and append -- <exact search topic> for searches."
CATALOG = {
    "time": "current local time",
    "files": "list workspace filenames",
    "windows": "list supported open windows",
    "apps": "list supported applications",
    "documents": "search indexed documents",
    "research": "search saved research",
    "local_search": "search documents first, then saved research only if no matches",
    "web": "external web search with separate approval",
}
SEARCH = {"documents", "research", "local_search", "web"}
TOOLS = {"time": "get_current_time", "files": "list_files", "web": "web_search"}


def available(request, topic):
    names = set(CATALOG)
    if not topic:
        names -= SEARCH
    if not re.search(r"\b(web|internet|online)\b", request, re.I):
        names.discard("web")
    for name, tool in TOOLS.items():
        required = permissions.Decision.CONFIRM if name == "web" else permissions.Decision.ALLOW
        if permissions.TOOLS.get(tool) is not required:
            names.discard(name)
    for name in ("time", "files"):
        if permissions.ROUTES.get(name) is not permissions.Decision.ALLOW:
            names.discard(name)
    if permissions.WINDOWS.get("/windows") is not permissions.Decision.ALLOW:
        names.discard("windows")
    return names


def propose(request, names):
    from local_provider import LocalProvider

    catalog = "\n".join(f"{name}: {label}" for name, label in CATALOG.items() if name in names)
    instructions = f"""Select tools to fulfill the request, in order. Return only a JSON array of
one to four distinct tool names from the catalog below. The caller supplies any search topic.
Never infer additional tasks. If any part is unsupported, return [].
Use local_search only for a generic local search. For both documents and saved research
select documents and research separately. Do not use web unless explicitly requested.
Catalog:
{catalog}"""
    return LocalProvider().propose_steps(instructions, request)


def select(response, names):
    if not isinstance(response, str) or len(response) > 512:
        raise ValueError
    plan = json.loads(response)
    if (not isinstance(plan, list) or not 1 <= len(plan) <= 4
            or any(not isinstance(name, str) or name not in names for name in plan)
            or len(set(plan)) != len(plan)
            or ("local_search" in plan and {"documents", "research"}.intersection(plan))):
        raise ValueError
    return plan


def execute(name, topic, desktop_read, guard):
    if name in TOOLS:
        from tools import execute_tool
        result = execute_tool(TOOLS[name], {"query": topic} if name == "web" else {})
        if result.get("status") != "success":
            raise ValueError
        return json.dumps(result["result"], ensure_ascii=True, indent=2)
    if name in {"windows", "apps"}:
        return desktop_read("/" + name)
    if name in {"documents", "local_search"}:
        from document_rag import DocumentIndex
        hits = DocumentIndex().search(topic)
        if hits:
            return "\n".join(f"{ascii(file)} {location}\n> {ascii(text)}"
                             for _, file, location, text in hits)
        if name == "documents":
            return "No indexed document matches."
        guard()
        print("No document matches. Checking saved research.")
    if name in {"research", "local_search"}:
        import research_memory
        return research_memory.retrieve(research_memory.entries(), topic, False)
    raise ValueError


_INTENT = {
    "time": r"\b(time|clock|date)\b",
    "files": r"\b(files?|filenames?|workspace)\b",
    "windows": r"\bwindows?\b",
    "apps": r"\b(apps?|applications?|programs?)\b",
    "documents": r"\b(documents?|docs?)\b",
    "research": r"\bresearch\b",
    "local_search": r"\b(search locally|local search|search local knowledge)\b",
}


def correction_options(request, topic, completed):
    names = {name for name, pattern in _INTENT.items() if re.search(pattern, request, re.I)}
    names &= available(request, topic) - set(completed)
    if "local_search" in completed:
        names -= {"documents", "research"}
    if {"documents", "research"}.intersection(completed) or {"documents", "research"}.intersection(names):
        names.discard("local_search")
    return names


def propose_correction(request, completed, names):
    from local_provider import LocalProvider

    catalog = "\n".join(f"{name}: {label}" for name, label in CATALOG.items() if name in names)
    instructions = f"""Choose only missing tools. Already finished: {', '.join(completed)}.
Ignore completed parts of the request. Return a JSON array of distinct available names
for the remaining tasks or [] if none apply. The caller supplies any search topic.
Available choices:
{catalog}"""
    return LocalProvider().additional_tools(instructions, request, names, 4 - len(completed))


def _correct(memory, request, topic, allowed, desktop_read):
    if memory.correction_start is not None:
        return "Correction already attempted. Use /context show."
    if memory.status != "completed" or len(memory.results) != len(memory.plan):
        return "Stopped runs cannot be resumed. Check /context show."
    if len(memory.plan) >= 4:
        return "The four-tool limit has been reached."

    def candidates():
        return correction_options(request, topic, memory.plan)

    def guard():
        if (not allowed() or not permissions.route_allowed("local")
                or agent_context.CURRENT.get() is not memory):
            raise PermissionError

    try:
        guard()
        report, verdict = memory.evaluate()
        guard()
        if verdict not in {"partial", "insufficient"}:
            return report + "\nNo correction proposed."
        print(report)
        names = candidates()
        if not names:
            return "No unused local tools available."
        raw = propose_correction(request, memory.plan, names)
        guard()
        try:
            extra = select(raw, names & candidates())
            if len(memory.plan) + len(extra) > 4:
                raise ValueError
        except ValueError:
            return "No valid additional tools proposed. Original run preserved."
        preview = "\n".join(f"{i}. {CATALOG[name]}" for i, name in enumerate(extra, len(memory.plan)+1))
        if SEARCH.intersection(extra):
            preview += f"\nOriginal topic: {topic}"
        reply = auth.terminal_input(f"Additional local steps\n{preview}\nAppend and run once? [y/N] ")
        if not permissions.confirmed(reply):
            audit.record("agent", "cancelled", "/context")
            return "Correction declined. Original run preserved."
        guard()
        if not set(extra) <= candidates():
            raise PermissionError
        memory.correction_start = len(memory.plan) + 1
        memory.plan += tuple(extra)
        memory.status = "running"
        audit.record("agent", "allowed", "/context")
        for name in extra:
            guard()
            print(f"Step {len(memory.results)+1}/{len(memory.plan)}  {CATALOG[name]}")
            output = execute(name, topic, desktop_read, guard)
            guard()
            memory.record(output)
            print(output)
        memory.status = "completed"
        audit.record("agent", "success", "/context")
        report = memory.review()
        guard()
        return report
    except auth.Locked:
        memory.clear()
        raise
    except (KeyboardInterrupt, EOFError):
        audit.record("agent", "cancelled", "/context")
        return "Correction interrupted. Check /context show."
    except Exception:
        audit.record("agent", "failed", "/context")
        return "Correction stopped. Check permissions and /context show."
    finally:
        if memory.status == "running":
            memory.status = "stopped"


def context_command(argument, *, active, desktop_read):
    memory = agent_context.CURRENT.get()
    if not active() or memory is None:
        return "Agent context requires an authenticated terminal."
    if argument == "clear":
        memory.clear()
        audit.record("agent", "removed", "/context")
        return "Agent context cleared."
    if not memory.plan:
        return "No retained agent run."
    request, _, topic = memory.request.partition(" -- ")

    def allowed():
        return active() and set(memory.plan) <= available(request, topic)

    if not allowed():
        return "Context access denied. Tool permissions changed."
    if argument == "show":
        return memory.show()
    if argument == "correct":
        return _correct(memory, request.strip(), topic.strip(), allowed, desktop_read)
    action, _, question = argument.partition(" ")
    question = question.strip()
    review = argument == "review"
    if not review and (action != "ask" or not question or len(question) > 400
                       or not question.isprintable() or sensitive(question) or suspicious(question)):
        return agent_context.USAGE
    if not permissions.route_allowed("local"):
        return "Local AI access denied."
    try:
        result = memory.review() if review else memory.ask(question)
    except (KeyboardInterrupt, EOFError):
        return "Context request cancelled."
    except Exception:
        audit.record("agent", "failed", "/context")
        return "No validated local answer. Try /context show."
    if not allowed() or not permissions.route_allowed("local"):
        return "Context access denied."
    return result


def run(argument, *, active, desktop_read):
    memory = None
    request, separator, topic = argument.partition(" -- ")
    request, topic = request.strip(), topic.strip()

    def guard():
        if not active() or not permissions.route_allowed("local"):
            raise PermissionError

    try:
        guard()
        if (not request or not argument.isprintable() or len(request) > 500 or len(topic) > 400
                or (separator and not topic) or sensitive(argument) or suspicious(argument)):
            audit.record("agent", "invalid", "/agent")
            return USAGE
        names = available(request, topic)
        response = propose(request, names)
        guard()
        try:
            plan = select(response, names & available(request, topic))
            if topic and not SEARCH.intersection(plan):
                raise ValueError
        except ValueError:
            audit.record("agent", "invalid", "/agent")
            return "No valid tool sequence. Nothing ran. " + USAGE
        preview = "\n".join(f"{i}. {CATALOG[name]}" for i, name in enumerate(plan, 1))
        if topic:
            preview += f"\nSearch topic: {topic}"
        if not permissions.confirmed(auth.terminal_input(
                f"Proposed tools\n{preview}\nKeep filtered excerpts in this session. "
                "Run once? [y/N] ")):
            audit.record("agent", "cancelled", "/agent")
            return "Tool sequence cancelled."
        guard()
        memory = agent_context.CURRENT.get()
        if memory is not None:
            memory.begin(argument, plan)
        for i, name in enumerate(plan, 1):
            guard()
            if not set(plan[i-1:]) <= available(request, topic):
                raise PermissionError
            print(f"Step {i}/{len(plan)}  {CATALOG[name]}")
            output = execute(name, topic, desktop_read, guard)
            guard()
            if memory is not None:
                memory.record(output)
            print(output)
        if memory is not None:
            memory.status = "completed"
        audit.record("agent", "success", "/agent")
        return f"Tool sequence completed. Steps executed: {len(plan)}. Evaluate with /context review."
    except auth.Locked:
        agent_context.clear()
        audit.record("agent", "cancelled", "/agent")
        raise
    except (KeyboardInterrupt, EOFError):
        audit.record("agent", "cancelled", "/agent")
        return "Tool sequence cancelled."
    except PermissionError:
        audit.record("agent", "denied", "/agent")
        return "Agent stopped. Check terminal access and permissions."
    except Exception:
        audit.record("agent", "failed", "/agent")
        return "Agent stopped. Local planning or a selected tool failed or was declined."
    finally:
        if memory is not None and memory.status == "running":
            memory.status = "stopped"
