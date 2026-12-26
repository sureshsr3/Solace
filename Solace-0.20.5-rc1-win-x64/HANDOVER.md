# Solace production handover

**Decision on 15 December 2026 — approve a supervised, single-owner Windows pilot. Hold wider distribution.** No personal installation was upgraded, no live account was enrolled, and no package was published. This handover covers the tested candidate. The application is a Windows desktop assistant with a local API. It is unsuitable for unattended, public or multi-tenant hosting.

Start with the [feature inventory](FEATURES.md) for command and API coverage. Use [RELEASE.md](RELEASE.md) for the detailed install procedure. This document and the inventory are companions to the existing candidate. Extract them beside the package guides if working outside Git.

## Build of record

| Item | Verified value |
| --- | --- |
| Candidate | `Solace-0.20.5-rc1-win-x64.zip` · 82,571,465 bytes |
| Git revision | `e90243305b32ba75d2ac7a5f8f52fd3ad849e3b9` |
| SHA-256 | `6497a06b688ba6a3967b6b07792a5eadb504d6f4eadff4799c4f2c7cef6585c0` |
| Prior build | `0.19.6-rc1` · `74d0672` |
| Environment | Windows x64, standard CPython 3.13.1 with venv and pip, one development machine |
| Package audit | 152 committed source files, 47 pinned wheels and build identity matched. Two builds produced the same hash. Negative checks rejected an incorrect checksum and an unexpected data file. |

Use `BUILD.txt` inside the ZIP to identify the build. The terminal greeting still says `v0.2`.
A checksum must come through a trusted channel. The archive is unsigned.

### Evidence and limits

The Phase 20.5 candidate assessment recorded 548 passing Python tests, nine passing
JavaScript tests, a clean offline install, dependency checks and no flagged entries
in the PyPI review at that time. Recheck advisories before any new rollout.
The Phase 20.6 audit verified the candidate against its Git commit. It adds
documentation and maintainer checks outside this ZIP.

- Live local inference passed with synthetic data, including chat streaming, background tasks, hybrid retrieval and recovery of memory, conversations and documents. A changed source was excluded after restore.
- Headless Edge exercised synthetic voice, login, saved chat, keyboard use and cancellation at 1200, 360 and 320 CSS pixel widths. There is no physical-device or screen-reader sign-off.
- Failure tests exercised limited retries, service cooldowns, interrupted streams, failed writes and resumed work. Some failures use a simulated clock and temporary stores. No real disk was filled.
- A copied owner account, memory and conversation history from the prior build survived a rehearsal. The preserved original opened under the old build. No independent machine or full personal-state migration was tested.
- Cache and document tests cover synthetic workload performance. They establish no response-time target for model inference. The local QA record is `dist/Solace-0.20.5-rc1-QA.md`.

## Open decisions and release criteria

The roles below are proposed responsibilities. No external approver is assumed.

| Priority and scope | Responsible role | Evidence needed to close |
| --- | --- | --- |
| Before moving personal data | Owner | Verify each in-use vault and rehearse its restoration on a disposable copy. Include workflow, research, learning and skill history where present. Confirm enrollment, workspace originals, reminders, pending jobs, custom plugins and voice settings. Keep the prior installation intact. |
| Before relying on recovery | Owner | Protect a separate drive copy, document Windows profile recovery and demonstrate a decryptable restore. Choose acceptable data loss and downtime. There is no verified off-site recovery or automatic cross-machine key migration. |
| Before sharing the build | Release maintainer | Validate installation, upgrades and rollback on another Windows x64 machine. Review third-party redistribution terms, sign or establish authenticated distribution, publish a trusted digest and align the terminal version with the build. |
| Before enabling cloud use | Owner | With authorized test credentials, check a harmless Gemini turn, usage accounting and failure handling. Review what may leave the machine. No live cloud validation was performed. |
| Before using mobile or voice in practice | Device tester | Verify pairing, expiration, disconnect and reconnect on a physical phone. Try actual microphone, speaker, wake phrase, interruption and cancellation in a private space. |
| Before accessibility or desktop compatibility claims | Device tester | Check screen-reader announcements, keyboard-only operation, zoom, DPI scaling and approved actions on target Windows applications. Record versions and failures. |
| Before broader service commitments | Maintainer | Define target hardware and load, measure sustained latency and recovery, and schedule ongoing dependency and security reviews. Treat the current deployment as single-owner. |

## First pilot session

1. Verify the archive against the digest above with `Get-FileHash .\Solace-0.20.5-rc1-win-x64.zip -Algorithm SHA256`. Stop on any difference.
2. Extract to a new, short, private directory. In PowerShell, run these commands from that folder. No administrator access or global package installation is intended.

```powershell
python --version
python install.py
python install.py --check
.\.venv\Scripts\python.exe configuration.py
.\.venv\Scripts\python.exe system_check.py
```

3. For a **new** installation only, run `.\.venv\Scripts\python.exe main.py --setup` in a private terminal. Protect the owner passphrase and `data/owner.auth`. For an upgrade, follow the copy procedure below and retain the original identity.
4. For local chat start Ollama with `qwen2.5:3b`. Add `nomic-embed-text` for embeddings and `moondream` for vision. These model files and system software are separate. For a local web pilot run `.\.venv\Scripts\python.exe api.py`. Use the printed loopback address and launch token privately. Start with a harmless temporary question. Keep the listener on loopback.
5. For the terminal, set `GEMINI_MODEL` and `GEMINI_API_KEY` privately using `env.example` as a reference. Check `.\.venv\Scripts\python.exe configuration.py --terminal` before running `.\.venv\Scripts\python.exe main.py`. Ordinary terminal questions may reach the cloud. Use explicit local commands for private work.
6. Confirm owner access, a temporary reply and lock. A live test with `.\.venv\Scripts\python.exe system_check.py --live` uses temporary data. Inspect indexing output for hybrid mode. The offline test alone cannot establish model availability.

**Stop the pilot** on unauthorized access, unexplained data disclosure, failed vault verification, an unverified migration or an unrecoverable write. Preserve the affected copy, avoid further writes and follow the response steps below.

## Data ownership and retention

| Store | Contents and recovery boundary |
| --- | --- |
| `data/memory.db`, `documents.db`, `conversations.db` | Personal facts, document index and saved chats. Restore matching source documents separately. |
| `data/workflows.db`, `research.db`, `skills.db`, `learning.db` | Saved workflow templates, research excerpts, skill revision history, preferences, ratings and corrections. Active plugin files are separate. |
| `data/owner.auth` | Owner verification and cooldown state. Keep a protected copy after enrollment and password changes. There is no built-in forgotten-passphrase reset. |
| `data/tasks.db`, `voice.settings`, `audit.db` | Queue and mission state, saved reminders and suggestion scores, voice preferences, encrypted audit and error history. Outside the seven-database backup set. |
| `workspace/`, `plugins/`, `.env` | Originals, active definitions and private settings. Protect separately. Review changes before enabling custom skills. Never add credentials to a release or incident report. |

The encrypted snapshots use Windows account protection. A new Windows profile may
be unable to decrypt them. The owner passphrase alone cannot restore them.
The first authenticated daily check backs up existing registered vaults. New data
after that check can be absent until a later snapshot. Automatic retention defaults
to seven verified copies per database on the same drive. Closing Solace stops
automatic work. Deleted content can remain in older copies. See [STORAGE.md](STORAGE.md).

## Routine operation and incidents

| Observation | Response and acceptance check |
| --- | --- |
| Start of session | Check `/diagnostics` or owner `GET /api/v1/ready`. Public `GET /health` only checks that the server responds. Verify a real local answer separately. |
| Slow or unavailable replies | Inspect `/resources`, `/cache` and `/recovery`. Verify disk space, Ollama and model names. After a cooldown, submit one safe new request. Check history before repeating interrupted work. |
| Failed task or write | Review `/tasks`, `/result <id>`, `/errors` and `/audit`. Preserve the existing data and verify the affected vault before retrying. Confirm the prior revision and avoid duplicate actions. |
| Suspected token disclosure | Revoke the affected grant or close the API session with owner `DELETE /api/v1/session`. Stop the involved servers and reauthenticate. Browser Disconnect only clears the tab. Rotate affected provider credentials if necessary. Confirm previous credentials no longer work. |
| Backup or integrity warning | Close clients. Preserve all versions and inspect available space and the Windows profile. Run the verification and drill below. Never overwrite the only remaining copy. |
| End of session | Review pending work, stop voice activity, lock or exit the terminal and stop unused API and mobile processes. Preserve only the audit ID, UTC time, run ID, build, failure category and redacted reproduction steps for incident review. |

### Upgrade, restore and rollback

Stop all clients and workers before copying data. From the old installation, with
owner access, run the following after important changes and before an upgrade.

```powershell
.\.venv\Scripts\python.exe vault.py verify
.\.venv\Scripts\python.exe vault.py backup
.\.venv\Scripts\python.exe vault.py drill
```

A passing drill verifies available generated backups. Compare its filenames with
each store you require. Preserve an independent copy of the entire stopped
installation. Install and test the candidate separately before copying `data/`,
`workspace/`, reviewed custom definitions and private settings. Keep the new
virtual environment. Verify the copy with `vault.py verify` before startup.
Check pending jobs and reminders before normal terminal login because they can resume.

For one damaged vault, preserve the damaged file under a different name first.
Use `.\.venv\Scripts\python.exe vault.py restore <verified-filename>` with the
actual backup basename, then repeat verification. Restore refuses to replace a
live database. For rollback, stop the new version, retain its newer data separately
and reopen the previous installation with its original files. Never point two
builds at shared live stores. Changes after cutover require reconciliation.

## Maintainer handoff

Use `python verify_release.py --commit e902433` from the source checkout with
the candidate ZIP and checksum in `dist/`. The explicit revision keeps verification
independent of subsequent documentation commits. A new release needs a new
version, updated guides, reviewed manifest and fresh QA evidence. Follow
[RELEASE.md](RELEASE.md) and record the commit, digest, environment, test results,
outstanding failures and approval decision. The source build tool refuses to
replace a different ZIP under the same version. The remaining guides cover
[access](AUTH.md), [privacy](PRIVACY.md), [API and phone](API.md),
[background jobs](TASKS.md), [desktop automation](DESKTOP.md),
[documents](DOCUMENTS.md), [plugins](PLUGINS.md) and [learning](LEARNING.md).
