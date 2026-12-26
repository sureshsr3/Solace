# Solace 0.20.5-rc1 for Windows x64

See [HANDOVER.md](HANDOVER.md) for the pilot decision, known gaps and operational
procedures, and [FEATURES.md](FEATURES.md) for the interface inventory.
The original candidate was built at `e902433`. To verify that ZIP from this
handover checkout, run `python verify_release.py --commit e902433`.

This release candidate packages the terminal, laptop and mobile API, web UI,
bundled plugins, documentation, tests and pinned Python wheels. It includes
Phase 20 credential checks, stream recovery, keyboard improvements, automatic
backups and cache improvements. BUILD.txt identifies the source commit.

## Install a fresh copy

Use Windows x64 and standard 64-bit CPython 3.13 with venv and pip. In a
private PowerShell window, compare the ZIP hash with a trusted release hash.
A matching checksum detects changes. It does not authenticate the publisher.
Extract to a new, short, writable folder under your own Windows account.
Keep the app outside shared folders. Run these commands inside the extracted
Solace folder.

~~~powershell
python --version
python install.py
python install.py --check
.\.venv\Scripts\python.exe main.py --setup
~~~

The installer creates a local virtual environment, installs the pinned
wheels offline and checks dependencies, imports and local configuration.
It does not start services, enroll an owner, overwrite .env or install
system software. Repeating installation reuses the environment. To recover
from an interrupted install, extract again to a fresh directory.
The installer validates downloaded wheel hashes during installation.
The check command verifies installed versions and imports.

Enroll before leaving the folder unattended. Follow [owner setup](AUTH.md).
For local chat, separately install and start Ollama and obtain the model
with `ollama pull qwen2.5:3b`. Embeddings use `nomic-embed-text` and vision
uses `moondream`. Model downloads require network access. Desktop browsing
requires Edge or Chrome. Voice and OCR rely on Windows components.

For the local web interface, run `.\.venv\Scripts\python.exe api.py`
and use the printed loopback address as described in [API.md](API.md).
For the terminal, create a private .env using env.example as a guide,
supply your Gemini key and model, then run the following.

~~~powershell
.\.venv\Scripts\python.exe configuration.py --terminal
.\.venv\Scripts\python.exe main.py
~~~

Use /diagnostics after login. Check /errors if a service fails.
Offline installation does not verify Gemini access or local inference.

## Upgrade and rollback

Before upgrading, close clients, run the old version's vault.py backup
and vault.py drill if available, and preserve a secure copy of the entire
old installation and workspace. Follow [storage recovery](STORAGE.md).
Backups alone omit credentials and other application state. Keep your
Windows profile. Install the new release separately and check it before
moving any data. For a compatible upgrade, with both versions stopped,
copy the complete data and workspace directories, private .env and custom
plugins into the new installation. Keep the existing owner identity and
skip enrollment. Verify with vault.py verify before opening the app.
Never run both versions against shared data. For rollback, stop the new
version and reopen the preserved old installation with its original data.
Preserve newer changes separately before rollback.

## Release checks

Run `python dependency_review.py` for an optional online check before
packaging. It queries the [PyPI JSON API](https://docs.pypi.org/api/json/)
with each package name and pinned version from requirements-windows.txt.
It compares wheel digests locally and reports yanked files and active
advisory IDs. Review any nonzero exit, including missing metadata.
The check covers the locked Python dependencies only. It cannot establish
the safety of application code, system components or the installed files.
Installation and the offline test suite do not run this online check.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe system_check.py
.\.venv\Scripts\python.exe stress_test.py
node --test tests/capture.test.js
~~~

The Python suite includes the offline system check. Run it separately to
diagnose an integration failure. It creates a disposable owner and workspace,
starts loopback HTTP servers on temporary ports, and simulates the Ollama
protocol. The scenario exercises owner and scoped access, streaming, stale
revision handling, background tasks, session lock and recovery. It restores
memory, conversations and the document index into an empty directory and
checks them through a second API server. The changed-document warning at
the end is expected. Original document files remain necessary for retrieval.

For live validation, start local Ollama with your configured chat model
and nomic-embed-text installed, then run the following optional checks.

~~~powershell
.\.venv\Scripts\python.exe system_check.py --live
.\.venv\Scripts\python.exe web_smoke.py
~~~

The live check sends synthetic questions and document content to loopback
Ollama. Look for hybrid indexing in the output. Keyword fallback can still
pass retrieval. Numeric checks expect the answers 7 and 9 in digits or
English words. The web check needs Edge and Windows speech components.
It uses a simulated microphone, a synthetic API identity and simulated
model responses. Neither check tests a physical phone or Gemini.

Run `python web_smoke.py --keyboard-only` to check the chat interface
without microphone or speech dependencies. Headless Edge exercises login,
dialog dismissal, multiline input, response cancellation, draft recovery
and starting a new conversation at 1200, 360 and 320 CSS pixels wide.
Also test manually with your preferred screen reader and device before
release. Browser automation only checks selected interactions and layout.

Node.js is optional for the JavaScript tests. Run release tests in a clean
copy before adding credentials or user files. For source maintainers,
choose a new version for changed builds, then review release-files.txt
and update it when adding modules. From a clean
Windows x64 Git checkout using Python 3.13, build with the following.

~~~powershell
python -m pip download --only-binary=:all: --require-hashes -r requirements-windows.txt -d dist/wheels
python build_release.py
python verify_release.py --extract
Get-FileHash dist\Solace-0.20.5-rc1-win-x64.zip -Algorithm SHA256
~~~

The builder uses committed files only. It checks the exact wheel set and
ZIP integrity, then writes the archive and SHA-256 file under dist.
Source installs without bundled wheels use pip's package index.

The source-only verifier checks manifest coverage, build identity, file
contents, wheel digests and the ZIP checksum against the checked-out commit.
Omit `--extract` to repeat verification. Extraction requires a new directory
under dist/qa and refuses to overwrite an earlier test installation.
Run installation and the release checks from that new folder. Before
distribution, record test results with the build hash, disclose any untested
hardware and services, and review upgrade and rollback on a disposable copy.
