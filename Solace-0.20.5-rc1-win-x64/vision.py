"""One approved local image per terminal request. No history or cloud fallback."""
import io
import json
import re
import os
from pathlib import Path
import stat
import subprocess

import auth
from evidence import EVIDENCE_RULES, suspicious
import permissions
from privacy import sensitive
import security_audit as audit

USAGE = "Use /vision describe <workspace image>, /vision text <workspace image> or /vision ask <workspace image> -- <question>."
FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
MAX_BYTES = 10_000_000
MAX_PIXELS = 16_000_000


def _parse(argument):
    mode, _, rest = argument.partition(" ")
    name, sep, question = rest.partition(" -- ")
    name, question = name.strip(), question.strip()
    if (mode not in {"ask", "describe", "text"} or (mode == "ask" and not question)
            or (mode != "ask" and sep) or len(question) > 400
            or not argument.isprintable() or sensitive(argument) or suspicious(argument)
            or "[img-" in question.lower() or not name or len(name) > 200 or name.startswith(".")
            or any(c in name for c in "/\\:") or os.path.isreserved(name)
            or Path(name).suffix.lower() not in FORMATS):
        raise ValueError
    if mode == "text":
        return name, None
    return name, question or "Describe the main visible objects, their colors and their arrangement."


def _identity(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not 0 < info.st_size <= MAX_BYTES):
        raise ValueError
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _target(name):
    root = permissions.WORKSPACE
    permissions.check_workspace(root)
    path = root / name
    if path.resolve(strict=True).parent != root.resolve(strict=True):
        raise ValueError
    return path, _identity(path.lstat())


def prepare(path, identity):
    if _target(path.name) != (path, identity):
        raise ValueError
    with path.open("rb") as source:
        if _identity(os.fstat(source.fileno())) != identity:
            raise ValueError
        data = source.read(MAX_BYTES + 1)
        if len(data) != identity[2] or _identity(os.fstat(source.fileno())) != identity:
            raise ValueError
    return _normalize(data, FORMATS[path.suffix.lower()])


def _normalize(data, fmt):
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data), formats=[fmt]) as image:
        if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
            raise ValueError
        if fmt == "BMP" and all(lo == hi for lo, hi in image.convert("RGB").getextrema()):
            raise ValueError("Blank window")
        oriented = ImageOps.exif_transpose(image)
        oriented.thumbnail((1280, 1280))
        rgba = oriented.convert("RGBA")
        clean = Image.new("RGB", rgba.size, "white")
        clean.paste(rgba, mask=rgba.getchannel("A"))
        output = io.BytesIO()
        clean.save(output, format="PNG")
        return output.getvalue()


SCREEN_USAGE = "Use /understand <app or window ID> [-- question], /screen <app or window ID> [-- question] or /visual <app or window ID> -- <control description>."


def screen_question(question):
    if not question:
        return "Describe the visible application, layout and controls in this screenshot."
    return _parse("ask screen.png -- " + question)[1]


def analyze_screen(data, question, active):
    text = _screen_answer(data, question, active)
    return "Local window estimate\n> " + text if text else None


def control_label(data, description, active):
    prompt = ("What is the exact text on " + description +
              "? Return only the visible label, or NONE if unclear.")
    text = _screen_answer(data, prompt, active)
    if not text:
        return None
    label = text.strip('"').strip()
    if not label or len(label) > 160 or label.startswith(("@", "/")) or label.casefold() == "none":
        return None
    return label


def _screen_answer(data, question, active):
    from local_provider import LocalProvider
    try:
        image = _normalize(data, "BMP")
        if not active():
            return None
        answer = LocalProvider().vision(image, question)
        if not active() or not isinstance(answer, str) or len(answer) > 4000:
            return None
        text = " ".join(answer.split())
        if text and text.isprintable() and not suspicious(text) and not sensitive(text):
            return text
    except Exception:
        return None
    return None


def understand(data, question, labels, active, *, summary_only=False):
    """Fuse one approved frame with nearby accessibility observations."""
    from local_provider import LocalProvider
    try:
        if not active():
            return None
        image = _normalize(data, "BMP")
        text = " ".join(_ocr(image).split())
        compact = re.sub(r"\s*([@.])\s*", r"\1", text)
        if (not active() or suspicious(text) or sensitive(text) or sensitive(compact) or not text.isprintable()
                or (not text and not labels)):
            return None
        provider = LocalProvider()
        estimate = provider.vision(image, question)
        if not active() or not isinstance(estimate, str):
            return None
        estimate = " ".join(estimate.split())
        if not estimate or not estimate.isprintable() or suspicious(estimate) or sensitive(estimate):
            return None
        sources = {"visual estimate": estimate[:600]}
        if text:
            sources["OCR"] = text[:850]
        if labels:
            sources["controls"] = labels
        payload = json.dumps({"question": question, "untrusted_evidence": sources}, ensure_ascii=False)
        instructions = EVIDENCE_RULES + (
            " Answer briefly about this window only. Prefer OCR for wording and controls for labels. "
            "The visual estimate may be wrong. Mention conflicts or uncertainty. Never perform actions."
        )
        response = json.loads(provider.role_response(instructions, payload))
        if not active() or not isinstance(response.get("response"), str):
            return None
        answer = " ".join(response["response"].split())
        if not answer or len(answer) > 2000 or not answer.isprintable() or suspicious(answer) or sensitive(answer):
            return None
        if summary_only:
            return answer if len(answer) <= 1000 else None
        return "Window estimate using " + ", ".join(sources) + "\n> " + answer
    except Exception:
        return None


def _ocr(image):
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-File",
         str(Path(__file__).with_name("image_ocr.ps1"))],
        input=image, capture_output=True, check=True, timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW)
    return result.stdout.decode("utf-8-sig").strip()


def run(argument, *, active):
    def allowed():
        return (active() and permissions.VISION is permissions.Decision.CONFIRM
                and permissions.route_allowed("local"))

    if not allowed():
        audit.record("agent", "denied", "/vision")
        return "Vision requires an authenticated terminal and local model access."
    try:
        name, question = _parse(argument)
        path, identity = _target(name)
    except (OSError, ValueError, RuntimeError):
        audit.record("agent", "invalid", "/vision")
        return USAGE + " Choose a regular PNG, JPEG or WebP file up to 10 MB."
    try:
        engine = "local Moondream" if question else "Windows OCR"
        reply = auth.terminal_input(
            f"Send this image to {engine}? Visible private details may be read.\n"
            f"{ascii(name)} | {identity[2]} bytes\n{question or 'Extract visible text'}\nAllow once? [y/N] ")
        if not permissions.confirmed(reply) or not allowed():
            audit.record("agent", "cancelled", "/vision")
            return "Vision cancelled."
        try:
            image = prepare(path, identity)
        except ImportError:
            return "Install requirements-vision.txt in the project environment."
        except Exception:
            audit.record("agent", "invalid", "/vision")
            return "Image changed, unreadable, animated or larger than 16 megapixels."
        if not allowed():
            return "Vision access lost."
        from local_provider import LocalProvider
        answer = LocalProvider().vision(image, question) if question else _ocr(image)
        if not allowed() or not isinstance(answer, str):
            raise ValueError
        if len(answer) > 4000:
            audit.record("agent", "blocked", "/vision")
            return "Output exceeds 4000 characters. Try a smaller crop."
        text = " ".join(answer.split())
        if not text:
            audit.record("agent", "invalid", "/vision")
            return "No readable content detected."
        if not text.isprintable() or suspicious(text) or sensitive(text):
            audit.record("agent", "blocked", "/vision")
            return "Vision output withheld by the content filter."
    except auth.Locked:
        audit.record("agent", "cancelled", "/vision")
        raise
    except (EOFError, KeyboardInterrupt):
        return "Vision cancelled."
    except Exception:
        audit.record("agent", "failed", "/vision")
        if question is None:
            return "Windows OCR unavailable. Check OCR language support."
        return "Local vision unavailable. Check Ollama and the moondream model."
    audit.record("agent", "success", "/vision")
    if question is None:
        return "Windows OCR estimate\n> " + text
    return "Local vision estimate\n> " + text
