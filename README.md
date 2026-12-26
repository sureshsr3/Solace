# Solace

A Windows voice assistant for asking questions and operating the active desktop. Say **Hey Solace** once, wait for the tone and ask a question. Follow up after each reply without repeating the wake phrase.

## What it does

- Transcribes speech with local Whisper models and speaks through Kokoro.
- Answers questions using Ollama and routes current information requests to web search.
- Reads a foreground window with Windows OCR, describes images and activates accessible controls.
- Opens apps, changes window layouts, switches browser tabs and prepares unsent Gmail drafts.
- Includes a terminal, web UI, API, memory and document retrieval, task scheduling and backup tools.

## Source setup

Use Windows x64, Python 3.13, Windows PowerShell and an English speech recognizer. Run from the repository root in a private Windows profile.

~~~powershell
Push-Location .\Solace-0.20.5-rc1-win-x64
python install.py
python install.py --check
.\.venv\Scripts\python.exe main.py --setup
Pop-Location

python -m venv .voice
.\.voice\Scripts\python.exe -m pip install -r requirements-voice.txt
.\.voice\Scripts\python.exe -c "from faster_whisper import WhisperModel; [WhisperModel(m,device='cpu',compute_type='int8') for m in ('base','small')]"
~~~

Place the Kokoro ONNX model and voice bank in **speech-models** as **kokoro-v1.0.onnx** and **voices-v1.0.bin**. Live mode loads speech assets locally. Install Ollama and obtain the models for the features you use.

~~~powershell
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
ollama pull moondream
.\Start-Live.ps1
~~~

The [usage guide](START-HERE.md) describes the configured laptop. A fresh clone does not install shortcuts or register automatic startup. The [core documentation](Solace-0.20.5-rc1-win-x64/FEATURES.md) covers the base release. Historical release hashes and acceptance results refer to earlier builds.

## Privacy and limitations

Live uses the unlocked Windows profile and enrolled owner record. People nearby can issue commands. Routine actions run immediately. Sensitive actions can require review or manual completion. Classification can miss sensitive details. Search queries leave the device, and confirmed compose links can include message text in browser history. Check the sender and recipient in Gmail before sending.

Screen control depends on what Windows exposes for the foreground app. Vision can be slow or inaccurate. Alarms require an awake, unlocked laptop and an active session.

## Tests

~~~powershell
.\Solace-0.20.5-rc1-win-x64\.venv\Scripts\python.exe -m unittest test_live test_live_browser test_live_goals test_live_screen
.\.voice\Scripts\python.exe -E -P test_live_dictation.py
~~~

The separate check_live scripts exercise visible desktop or browser windows. Use them only during an interactive test.
