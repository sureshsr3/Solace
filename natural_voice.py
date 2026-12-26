"""Local desktop narration. Only the explicit preview test writes audio to stdout."""
import concurrent.futures
import io
import struct
from functools import lru_cache
from pathlib import Path
import re
import sys
import wave
import winsound

import numpy as np
import onnxruntime as ort
from kokoro_onnx import Kokoro

MODELS = Path(__file__).resolve().parent / "speech-models"
VOICES = ("af_heart", "af_bella", "am_michael", "am_fenrir", "bf_emma")
RATE = 24000


def phrases(text, style, speed):
    text = re.sub(r"```.*?```", " Code is shown on screen. ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}|[-*])\s+", "", text)
    text = text.replace("**", "").replace("`", "").replace(" — ", ", ")
    for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n+", text.strip()):
        if not re.search(r"\w", part):
            continue
        question = part.endswith("?")
        bright = part.endswith("!")
        pace = (0.91, 1.0, 1.09)[speed]
        pause = 0.18
        if style == 0:
            pace *= 0.95 if question else 1.04 if bright else 0.99
            pause = 0.32 if question else 0.21
        elif style == 1:
            pace *= 0.93
            pause = 0.35
        else:
            pace *= 1.02 if question else 1.06
            pause = 0.16
        yield part.strip(), pace, pause


@lru_cache(maxsize=1)
def load_model():
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(MODELS / "kokoro-v1.0.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    return Kokoro.from_session(session, str(MODELS / "voices-v1.0.bin"))


def render(text, voice, style, speed):
    model = load_model()
    for phrase, pace, pause in phrases(text, style, speed):
        audio, rate = model.create(phrase, voice=voice, speed=pace,
                                   lang="en-gb" if voice.startswith("b") else "en-us")
        if rate != RATE:
            raise ValueError("Unexpected audio rate")
        yield (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes() + bytes(2 * int(rate * pause))


def wav(data):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes(data)
    return stream.getvalue()


def narrate(text, voice, style, speed, preview):
    blocks = render(text, VOICES[voice], style, speed)
    if preview:
        return wav(b"".join(blocks))
    else:
        # Generate the next sentence while Windows plays the previous one.
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            previous = None
            for block in blocks:
                if previous:
                    previous.result()
                previous = pool.submit(winsound.PlaySound, wav(block), winsound.SND_MEMORY)
            if not previous:
                raise ValueError("No speakable text")
            previous.result()
    return b""


def serve():
    # One private pipe per desktop chat. Keep model weights, not a reply cache.
    load_model()
    while True:
        header = sys.stdin.buffer.read(8)
        if not header:
            return
        size, voice, style, speed, preview = struct.unpack("<IBBBB", header)
        if size > 1024 * 1024 or voice >= len(VOICES) or max(style, speed) > 2 or preview > 1:
            raise ValueError("Bad speech request")
        data = sys.stdin.buffer.read(size)
        if len(data) != size:
            return
        audio = narrate(data.decode("utf-8"), voice, style, speed, preview)
        sys.stdout.buffer.write(struct.pack("<I", len(audio)) + audio)
        sys.stdout.buffer.flush()
        del data, audio


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        serve()
    else:
        voice, style, speed = map(int, sys.argv[1:4])
        text = sys.stdin.buffer.read().decode("utf-8-sig")
        sys.stdout.buffer.write(narrate(text, voice, style, speed, sys.argv[4:] == ["preview"]))
