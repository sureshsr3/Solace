"""Personal terminal entry point. Keep Gemini credentials out of child environments."""
from pathlib import Path
import os
import runpy
import sys

ROOT = Path(__file__).resolve().parent
APP = ROOT / "Solace-0.20.5-rc1-win-x64"
KEY = ROOT / "gemini.dpapi"
os.chdir(APP)
sys.path.insert(0, str(APP))

import configuration
import win32crypt


def configure():
    if any(os.environ.get(n) for n in ("GOOGLE_GEMINI_BASE_URL", "GOOGLE_VERTEX_BASE_URL",
                                      "GOOGLE_GENAI_USE_VERTEXAI", "GEMINI_API_KEY", "GOOGLE_API_KEY")):
        raise SystemExit("Conflicting cloud environment settings. Use a clean terminal.")
    try:
        key = win32crypt.CryptUnprotectData(KEY.read_bytes(), None, None, None, 1)[1].decode("utf-8")
    except Exception:
        raise SystemExit("Cannot unlock Gemini key. Check the Windows profile and gemini.dpapi.") from None
    configuration.file_values()["GEMINI_API_KEY"] = key
    configuration.preflight(cloud=True)


def main():
    configure()
    if sys.argv[1:] == ["--check"]:
        from agent import Agent
        agent = Agent()
        print("Terminal configuration valid. Gemini model:", agent.model)
        agent.provider.client.close()
        return
    if len(sys.argv) != 1:
        raise SystemExit("Use the terminal launcher or --check.")
    runpy.run_path(str(APP / "main.py"), run_name="__main__")


if __name__ == "__main__":
    main()
