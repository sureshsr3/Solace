"""Repeatable laptop acceptance checks. Run using the installed .venv Python."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HOME = Path(__file__).resolve().parent
APP = HOME / "Solace-0.20.5-rc1-win-x64"
PY = str(APP / ".venv/Scripts/python.exe")
PS = ["powershell.exe", "-NoProfile", "-STA", "-File"]


def main():
    failures = []

    def run(name, command, cwd=HOME, timeout=240):
        start = time.monotonic()
        print(f"Running {name}", flush=True)
        try:
            result = subprocess.run(command, cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            ok = result.returncode == 0
            for line in result.stdout.decode(errors="replace").splitlines():
                if line.startswith(("Ran ", "OK", "FAIL:", "ERROR:", "First visible", "Review ",
                                    "Verified request", "Saved stream", "Speech worker", "Laptop checks",
                                    "Web smoke", "100 exchanges", "# pass", "# fail")) or " CHECK " in line:
                    print(line[:180])
        except (OSError, subprocess.TimeoutExpired) as error:
            print(type(error).__name__)
            ok = False
        if not ok:
            failures.append(name)
        print(f"{'PASS' if ok else 'FAIL'} {name} ({time.monotonic()-start:.1f}s)", flush=True)

    # The packaged release suite must run without owner files, settings or real documents.
    with tempfile.TemporaryDirectory(prefix="solace-accept-") as tmp:
        for pattern in ("*.py", "*.ps1", "*.md", "*.txt", "env.example"):
            for source in APP.glob(pattern):
                shutil.copyfile(source, Path(tmp) / source.name)
        for name in ("tests", "web", "plugins"):
            shutil.copytree(APP / name, Path(tmp) / name, ignore=shutil.ignore_patterns("__pycache__"))
        run("packaged Python suite", [PY, "-E", "-m", "unittest", "discover", "-s", "tests", "-q"], tmp, 480)
        run("browser capture", ["node", "--test", "tests/capture.test.js"], tmp)
        run("live local recovery", [PY, "-E", "system_check.py", "--live"], tmp)
        run("Edge keyboard and simulated voice", [PY, "-E", "web_smoke.py"], tmp)
        run("cache and retrieval stress", [PY, "-E", "stress_test.py"], tmp)
    run("configuration", PS + ["Solace-Home.ps1", "-Check"])
    run("voice and app discovery", PS + ["Solace-Home.ps1", "-DeviceCheck"])
    run("dashboard", PS + ["Solace-Desktop.ps1", "-SelfTest"])
    run("desktop layouts", PS + ["test_chat_layout.ps1"])
    for name in ("answer_checks", "personal_backup", "context_memory", "desktop_recovery", "everyday", "desktop_chat"):
        run(name, [PY, "-I", f"test_{name}.py"], timeout=480)
    if failures:
        print("Failed checks:", ", ".join(failures))
        return 1
    print("All automated laptop checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
