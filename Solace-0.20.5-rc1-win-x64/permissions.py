"""Application policy. Keep terminal commands separate from model-callable tools."""
from enum import Enum
from types import MappingProxyType
from pathlib import Path
from privacy import sensitive, PrivacyError
from auth import terminal_input
import security_audit as audit

WORKSPACE = Path(__file__).resolve().parent / "workspace"


def check_workspace(root):
    if root.is_symlink() or root.is_junction():
        raise PermissionError("Invalid workspace")


class Decision(Enum):
    ALLOW = "allow"
    CONFIRM = "confirm each time"
    DENY = "deny"


SUGGESTED_WRITE = Decision.CONFIRM
BROWSER = Decision.CONFIRM
VISION = Decision.CONFIRM
PLUGIN_WRITE = Decision.CONFIRM
MEMORY_MAINTENANCE = Decision.CONFIRM
WINDOWS = MappingProxyType({
    "/windows": Decision.ALLOW,
    "/switch": Decision.CONFIRM,
    "/minimize": Decision.CONFIRM,
    "/maximize": Decision.CONFIRM,
    "/restore": Decision.CONFIRM,
    "/type": Decision.CONFIRM,
    "/shortcut": Decision.CONFIRM,
    "/move": Decision.CONFIRM,
    "/click": Decision.CONFIRM,
    "/snapshot": Decision.CONFIRM,
    "/understand": Decision.CONFIRM,
    "/visual": Decision.CONFIRM,
    "/screen": Decision.CONFIRM,
    "/ocr": Decision.CONFIRM,
    "/inspect": Decision.CONFIRM,
    "/activate": Decision.CONFIRM,
})
DESKTOP = MappingProxyType({
    "calculator": Decision.CONFIRM,
    "notepad": Decision.CONFIRM,
    "character-map": Decision.CONFIRM,
    "chrome": Decision.CONFIRM,
    "edge": Decision.CONFIRM,
    "brave": Decision.CONFIRM,
    "firefox": Decision.CONFIRM,
    "vscode": Decision.CONFIRM,
    "word": Decision.CONFIRM,
    "excel": Decision.CONFIRM,
    "powerpoint": Decision.CONFIRM,
    "onenote": Decision.CONFIRM,
})
TOOLS = MappingProxyType({
    "get_current_time": Decision.ALLOW,
    "list_files": Decision.ALLOW,
    "web_search": Decision.CONFIRM,
})
ROUTES = MappingProxyType({
    "cloud": Decision.ALLOW,
    "local": Decision.ALLOW,
    "memory": Decision.ALLOW,
    "time": Decision.ALLOW,
    "files": Decision.ALLOW,
})
# Only a direct terminal command can request these operations.
BACKGROUND = MappingProxyType({
    "/local": "local", "/ask-memory": "memory",
    "/ask-docs": "local", "/search-docs": "local",
})
NO_ARGUMENT = frozenset({"/apps", "/windows", "/memories", "/docs", "/permissions", "/lock", "/audit", "/tasks",
                         "/schedules", "/cache", "/clear-cache", "/recovery", "/resources", "/diagnostics", "/errors"})
PLUGIN_REPORTS = frozenset({"/resources", "/recovery", "/cache", "/tasks", "/schedules", "/permissions"})
COMMANDS = NO_ARGUMENT | frozenset(WINDOWS) | {
    "/maintain", "/learn", "/plugins", "/skill", "/context", "/mission", "/team", "/vision",
    "/open", "/find-app", "/plan", "/ai-plan", "/goal", "/workflow", "/browser", "/research", "/agent",
    "/suggest", "/remind", "/rules", "/events", "/async", "/persist", "/result", "/cancel", "/forget-task", "/priority", "/schedule",
    "/remember", "/recall", "/forget", "/semantic", "/hybrid",
    "/ask-memory", "/local", "/index", "/unindex", "/search-docs", "/ask-docs",
}


def route_allowed(route):
    allowed = ROUTES.get(route, Decision.DENY) is Decision.ALLOW
    audit.record("route", "allowed" if allowed else "denied", route)
    return allowed


def confirmed(reply):
    return reply.strip().casefold().rstrip(".!") in {"y", "yes"}


def approve_suggestion(reply):
    return SUGGESTED_WRITE is Decision.CONFIRM and confirmed(reply)


def authorize_tool(name, arguments):
    """Return an error on refusal. Never accept approval from tool arguments."""
    if not isinstance(name, str) or TOOLS.get(name, Decision.DENY) is Decision.DENY:
        return "Permission denied"
    if not isinstance(arguments, dict):
        return "Invalid arguments"
    if name == "web_search":
        query = arguments.get("query")
        if (set(arguments) != {"query"} or not isinstance(query, str)
                or not query.strip() or len(query) > 500 or not query.isprintable()):
            return "Invalid arguments"
        if sensitive(query):
            audit.record("privacy", "blocked", "search")
            return str(PrivacyError())
    elif arguments:
        return "Invalid arguments"

    if TOOLS[name] is Decision.ALLOW:
        return None
    if name == "web_search" and TOOLS[name] is Decision.CONFIRM:
        print("\n[External search requested]")
        print("Query:", ascii(query))
        try:
            if confirmed(terminal_input("Allow this search? (y/n): ")):
                return None
        except (EOFError, KeyboardInterrupt):
            pass
        return "Search denied by user"
    return "Permission denied"


def authorize_command(command, argument):
    if command not in COMMANDS:
        return "Unknown command. Type /permissions to list available commands."
    if command in NO_ARGUMENT and argument:
        return f"Usage: {command}"
    if command not in NO_ARGUMENT and not argument:
        return f"Missing argument for {command}."
    return None


def describe():
    lines = [f"Tool {name}: {rule.value}" for name, rule in TOOLS.items()]
    lines.extend(f"Route {name}: {rule.value}" for name, rule in ROUTES.items())
    lines.extend(f"Desktop /open {name}: {rule.value}" for name, rule in DESKTOP.items())
    lines.extend(f"Window {name}: {rule.value}" for name, rule in WINDOWS.items())
    lines.extend([
        f"Browser inspection: {BROWSER.value}",
        f"Local image analysis: {VISION.value}",
        "Terminal only: " + ", ".join(sorted(COMMANDS)),
        "Plugin reports: " + ", ".join(sorted(PLUGIN_REPORTS)),
        f"Memory maintenance writes: {MEMORY_MAINTENANCE.value}",
        f"Plugin file changes: {PLUGIN_WRITE.value}",
        "Background queries: " + ", ".join(sorted(BACKGROUND)),
        f"Suggested memory writes: {SUGGESTED_WRITE.value}",
        "Unknown tools and commands: deny",
        "Privacy filter: Gemini, search, memory writes, document indexing and app logs",
        "Gemini can receive general chat and tool results, including workspace names.",
        "Use /local for local generation.",
    ])
    return "\n".join(lines)
