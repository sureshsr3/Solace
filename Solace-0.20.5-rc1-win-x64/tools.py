from datetime import datetime
import security_audit as audit
from auth import Locked
from itertools import islice
import error_tracking
from web_search import web_search
from permissions import WORKSPACE, authorize_tool, check_workspace



def get_current_time():
    return datetime.now().astimezone().isoformat()


def list_files():
    check_workspace(WORKSPACE)

    WORKSPACE.mkdir(exist_ok=True)

    return [
        file.name
        for file in islice(WORKSPACE.iterdir(), 100)
        if not file.name.startswith(".")
        and not file.is_symlink()
        and not file.is_junction()
    ]


ALLOWED_TOOLS = {
    "get_current_time": get_current_time,
    "list_files": list_files,
    "web_search": web_search
}


def execute_tool(name, arguments):

    # Execute the same argument snapshot that was shown for approval.
    if isinstance(arguments, dict):
        arguments = dict(arguments)
    try:
        error = authorize_tool(name, arguments)
    except Locked:
        audit.record("tool.permission", "cancelled", name)
        raise
    if error or name not in ALLOWED_TOOLS:
        audit.record("tool.permission", "invalid" if error == "Invalid arguments" else "denied", name)
        return {"error": error or "Permission denied"}

    audit.record("tool.permission", "allowed", name)
    try:
        result = ALLOWED_TOOLS[name](**arguments)
        audit.record("tool.execution", "success", name)

        return {
            "status": "success",
            "result": result
        }

    except Exception as error:
        audit.record("tool.execution", "failed", name)

        error_tracking.capture("tool", error)

        return {"error": "Tool execution failed"}
