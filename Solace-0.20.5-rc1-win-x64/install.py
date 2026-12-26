"""Install Solace into a project-local Windows virtual environment."""
from pathlib import Path
import argparse
import sysconfig
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify an existing installation only")
    args = parser.parse_args()
    if sysconfig.get_platform() != "win-amd64" or sys.version_info[:2] != (3, 13):
        raise SystemExit("Use 64-bit Python 3.13 for Windows x64.")
    env = ROOT / ".venv"
    python = env / "Scripts" / "python.exe"
    if env.is_symlink() or env.is_junction():
        raise SystemExit("Use a local .venv directory.")
    if not python.is_file():
        if args.check or env.exists():
            raise SystemExit("Missing or incomplete .venv. Install in a fresh directory.")
        run(sys.executable, "-I", "-m", "venv", env)
    run(python, "-I", "-c", "import sys; sys.exit(sys.version_info[:2] != (3, 13) or sys.prefix == sys.base_prefix)")
    pip = [python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check"]
    if not args.check:
        wheels = ROOT / "wheels"
        if (ROOT / "BUILD.txt").exists() and not wheels.is_dir():
            raise SystemExit("Offline wheel folder missing. Extract the complete release ZIP.")
        source = ["--no-index", "--find-links", wheels] if wheels.is_dir() else []
        run(*pip, "install", "--only-binary=:all:", "--require-hashes", *source,
            "-r", ROOT / "requirements-windows.txt")
    run(*pip, "check")
    run(python, "-I", "-c", """
from importlib.metadata import version
from pathlib import Path
for line in Path("requirements-windows.txt").read_text(encoding="ascii").splitlines():
    name, expected = line.split()[0].split("==")
    if version(name) != expected:
        raise SystemExit(f"Unexpected version for {name}")
""")
    run(python, "-E", "configuration.py")
    run(python, "-E", "-c", "import main, api, mobile, playwright.sync_api, PIL.Image, pypdf, psutil")
    print("Installation checks passed. See RELEASE.md for owner setup and model requirements.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Installation check or command failed (exit {exc.returncode}).") from None
