"""Exercise post-wake recognition with local synthetic voices, without opening the mic."""
from pathlib import Path
import io
import struct
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_dictation import np, BLOCK, RATE, sd, detect, Dictation, Microphone
from types import SimpleNamespace
from faster_whisper.audio import decode_audio

def chunks(audio):
    samples = np.pad(audio, (4000, 30000))
    return (samples[i:i+BLOCK] for i in range(0, len(samples)-BLOCK+1, BLOCK))

sd.check_input_settings(channels=1, samplerate=RATE, dtype="float32")
model = Dictation()
mic = Microphone()
flags = SimpleNamespace(input_overflow=False)

def replay(audio):
    mic.listening = False
    for i in range(40):
        mic.receive(np.full((512, 1), float(i < 36), dtype=np.float32), 512, None, flags)
    assert mic.frames.qsize() == 4
    mic.listening = True
    blocks = mic.blocks()
    for frame in chunks(audio):
        for part in np.split(frame, 8):
            mic.receive(part[:, None], 512, None, flags)
        yield next(blocks)

assert detect(chunks(np.zeros(RATE, dtype=np.float32))) is None
print("Silence rejected", flush=True)
with subprocess.Popen([sys.executable, "-E", "-P", "natural_voice.py", "worker"],
                      stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
    for index, phrase in enumerate(["What time is it?", "Open Calculator.", "What is the weather in Boston?",
                                    "Search for the latest news about Mars.", "How does a solar eclipse work?",
                                    "Can you keep an eye on it?", "Can you set the alarm?"]):
        data = phrase.encode()
        child.stdin.write(struct.pack("<IBBBB",len(data), index % 5, 0, 1, 1) + data)
        child.stdin.flush()
        size, = struct.unpack("<I",child.stdout.read(4))
        audio = decode_audio(io.BytesIO(child.stdout.read(size)), sampling_rate=RATE)
        if index >= 5:
            audio = np.insert(audio, len(audio)//2, np.zeros(int(.8*RATE))) * .2
        heard = model.recognize(detect(replay(audio * .12), 60))
        print(index, heard, flush=True)
        assert heard.lower().strip(" .?!") == phrase.lower().strip(" .?!"), phrase
    child.stdin.close()
