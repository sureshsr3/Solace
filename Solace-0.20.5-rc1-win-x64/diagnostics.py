"""On-demand local readiness probes. Never return raw dependency output."""
import http.client
import json
import shutil

from local_provider import LocalProvider
from vault import database
from configuration import HOST, settings

MAX_RESPONSE = 1024 * 1024


def _memory(path):
    with database(path, "memory") as conn:
        conn.execute("SELECT id, key, value, created_at, updated_at FROM memories LIMIT 0")
        return "ok" if conn.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok" else "invalid"


def _disk(path):
    return "ok" if shutil.disk_usage(path.parent).free >= settings().minimum_free_mib * 1024 * 1024 else "low"


def _model():
    connection = http.client.HTTPConnection(HOST, settings().ollama_port, timeout=2)
    try:
        connection.request("GET", "/api/tags")
        response = connection.getresponse()
        if response.status != 200:
            return "unavailable"
        data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            return "invalid"
        models = json.loads(data)["models"]
        if not isinstance(models, list):
            return "invalid"
        expected = LocalProvider().model
        if ":" not in expected:
            expected += ":latest"
        return "ok" if any(item["name"] == expected for item in models) else "missing"
    finally:
        connection.close()


def readiness(memory):
    checks = {}
    for name, probe in (("memory", lambda: _memory(memory.db_path)),
                        ("disk", lambda: _disk(memory.db_path)), ("ollama", _model)):
        try:
            checks[name] = probe()
        except Exception:
            # Vault and transport errors can contain private paths or response data.
            checks[name] = "unavailable"
    ready = all(value == "ok" for value in checks.values())
    return {"status": "ready" if ready else "not_ready", "checks": checks}


def report(memory):
    result = readiness(memory)
    lines = ["Local readiness: " + result["status"]]
    advice = {
        "memory": "Check the vault and Windows profile before restoring a backup.",
        "disk": f"Check the data drive and keep at least {settings().minimum_free_mib} MiB free.",
        "ollama": "Check Ollama and verify the installed model with ollama list.",
    }
    for name, status in result["checks"].items():
        lines.append(f"{name}: {status}" + (" - " + advice[name] if status != "ok" else ""))
    return "\n".join(lines)
