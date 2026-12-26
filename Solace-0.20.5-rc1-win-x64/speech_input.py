"""Local Windows speech workers. All audio and text travel through pipes."""
import os
from functools import lru_cache
from pathlib import Path
import subprocess
from threading import BoundedSemaphore

MAX_BYTES = 30 * 16000 * 2
WAKE_BYTES = 4 * 16000 * 2
CONTENT_TYPE = "application/octet-stream"
_SLOT = BoundedSemaphore(1)


class SpeechBusy(Exception):
    pass


def _run(script_name, data, *options):
    if not _SLOT.acquire(blocking=False):
        raise SpeechBusy
    try:
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        script = Path(__file__).with_name(script_name)
        result = subprocess.run(
            [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(script), *options],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=45, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.stdout
    finally:
        _SLOT.release()


def transcribe(audio):
    return _run("recognize.ps1", audio).decode("utf-8-sig").strip()


def wake_match(audio):
    verdict = _run("recognize.ps1", audio, "-WakeOnly").strip()
    if verdict not in (b"match", b"miss"):
        raise ValueError("Unexpected wake response")
    return verdict == b"match"


@lru_cache(maxsize=1)
def voices():
    output = _run("synthesize.ps1", b"", "-ListVoices").decode("utf-8-sig")
    return tuple(dict.fromkeys(name for name in output.splitlines() if name.strip()))


def synthesize(text, rate, voice=""):
    payload = f"{rate}\n{text}"
    if voice:
        if voice not in voices():
            raise ValueError("Unknown voice")
        payload = voice + "\n" + payload
    data = _run("synthesize.ps1", payload.encode("utf-8"), *(["-Named"] if voice else []))
    if len(data) <= 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("Invalid speech output")
    return data
