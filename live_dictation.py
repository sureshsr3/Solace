"""Local post-wake English dictation. No audio files or external requests."""
import queue
import json
import os
import re
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from faster_whisper.vad import get_vad_model

RATE = 16000
BLOCK = 4096


def normalize(samples):
    peak = float(np.max(np.abs(samples)))
    return samples * min(32.0, 0.86 / max(peak, 0.001))


def detect(blocks, wait_blocks=40):
    """Keep a lead-in for quiet first syllables and allow natural pauses."""
    audio = []
    first = last = None
    vad = get_vad_model()
    for block in blocks:
        audio.append(block)
        n = len(audio)
        recent = np.concatenate(audio[-6:])
        scores = vad(normalize(recent)).reshape(-1)[-8:]
        if np.count_nonzero(scores > (.35 if first is None else .22)) >= 2:
            if first is None:
                first = max(0, n - 4)
            last = n
        if first is None and n >= wait_blocks:
            return None
        if last and n - last >= 5:
            break
        if n >= 120:
            return None  # Don't act on a clipped request.
    if last is None:
        return None
    return normalize(np.concatenate(audio[first:last + 2]))


def transcribe(model, audio, beam_size=1, min_score=-.95, hints=None):
    if audio is None:
        return ""
    segments, _ = model.transcribe(audio, language="en", beam_size=beam_size,
                                   condition_on_previous_text=False, temperature=0, hotwords=hints)
    parts = []
    for part in segments:
        if part.avg_logprob < min_score or part.no_speech_prob > .75 or part.compression_ratio > 2.4:
            return ""
        parts.append(part.text)
    text = " ".join("".join(parts).split())
    if re.fullmatch(r"(?:thanks? for watching|thank you for watching|you|music|subtitles)[.!?]*", text, re.I):
        return ""
    return text


class Dictation:
    def __init__(self):
        self.fast = self.load("base")
        self.fallback = None

    @staticmethod
    def load(name):
        return WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)

    def recognize(self, samples, hints=None):
        if samples is None:
            return ""
        text = transcribe(self.fast, samples, beam_size=3, min_score=-.48, hints=hints)
        if text:
            return text
        if self.fallback is None:
            self.fallback = self.load("small")
        return transcribe(self.fallback, samples, beam_size=5, hints=hints)


class Microphone:
    """Keep the device open across turns. Ignore playback except its silent tail."""
    def __init__(self):
        self.frames = queue.Queue(maxsize=32)
        self.stream = None
        self.listening = False
        self.overflow = False

    def receive(self, data, frames, timing, flags):
        if not self.listening:
            while self.frames.qsize() >= 4:
                try:
                    self.frames.get_nowait()
                except queue.Empty:
                    break
        elif flags.input_overflow:
            self.overflow = True
        try:
            self.frames.put_nowait(data[:, 0].copy())
        except queue.Full:
            self.overflow = True

    def blocks(self):
        while True:
            block = np.concatenate([self.frames.get(timeout=2) for _ in range(8)])
            if self.overflow:
                raise OverflowError
            yield block

    def capture(self, follow):
        if self.stream is None:
            self.stream = sd.InputStream(channels=1, samplerate=RATE, dtype="float32",
                                         blocksize=512, callback=self.receive)
            self.stream.start()
        self.overflow = False
        self.listening = True
        print("MIC_READY", flush=True)
        try:
            return detect(self.blocks(), 60 if follow else 40)
        finally:
            self.listening = False

    def close(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.frames = queue.Queue(maxsize=32)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sd.check_input_settings(channels=1, samplerate=RATE, dtype="float32")
    model = Dictation()
    get_vad_model()
    print("READY", flush=True)
    mic = Microphone()
    try:
        for line in sys.stdin:
            mode, _, payload = line.strip().partition(" ")
            hints = ", ".join(json.loads(payload)) if payload else None
            if mode == "release":
                mic.close()
                print("RELEASED", flush=True)
                continue
            if mode not in ("ask", "follow"):
                break
            try:
                samples = mic.capture(mode == "follow")
            except (queue.Empty, OverflowError):
                mic.close()
                print("RETRY", flush=True)
                print("", flush=True)
                continue
            print("SILENCE" if samples is None else "THINKING", flush=True)
            result = model.recognize(samples, hints)
            if mode == "follow" and not result and samples is not None and len(samples) <= 7 * BLOCK:
                # A short rejected sound at the handoff may be playback echo.
                print("SHORT_REJECT", flush=True)
            else:
                print(result, flush=True)
            del samples
    finally:
        mic.close()


if __name__ == "__main__":
    main()
