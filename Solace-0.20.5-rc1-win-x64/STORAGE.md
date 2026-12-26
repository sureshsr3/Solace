# Encrypted storage on Windows

Install the storage dependencies in the same Windows virtual environment
used to run the assistant. Use Python 3.13 with SQLite serialization support.
Complete [owner enrollment](AUTH.md) after installing dependencies.
Vault commands require the owner passphrase.
From the project directory in PowerShell, run the following on a new checkout.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-vault.txt
.\.venv\Scripts\python.exe main.py --setup
.\.venv\Scripts\python.exe vault.py migrate
.\.venv\Scripts\python.exe vault.py verify
~~~

Close all assistant instances and SQLite clients before migration or recovery.
Migration skips missing databases and verifies already encrypted ones. For
each legacy SQLite file it first writes a separate encrypted backup, decrypts
and compares the staged bytes, then replaces the original with an independently
encrypted snapshot. Do not downgrade to a plaintext build on this data directory.

## Backups and recovery

After owner authentication, the terminal and API check for a verified
snapshot for the current UTC day. The terminal checks for a new day between
prompts and the API checks every minute while signed in. The first snapshot
of each day covers databases present at that check. Changes and new databases
afterward need another backup. No job runs while Solace is closed.

Automatic copies live in `data/automatic/`. The default is seven verified
generations per database. Set `SOLACE_BACKUP_COPIES` in the project `.env`
to a value from 0 to 30 and restart. Zero stops automatic copies and leaves
existing ones in place. After a successful new snapshot, rotation removes
older verified automatic copies beyond the limit. Damaged copies and manual
backups stay for owner review. Each snapshot needs space for the full
database plus the configured free disk reserve. A failure produces a warning
and an audit event. Restart to retry after addressing the cause.

Coverage includes memory, documents, conversations, workflows, research,
skill revisions and learning databases. Preserve workspace files, skill
definitions, configuration and account recovery information separately.
Task queues, voice preferences, audit logs and owner credentials are excluded.
Each database has its own recovery point. Restoring one can bring back
previously deleted data.

Saved [research reports](DESKTOP.md) use the encrypted `data/research.db` vault.
Vault verification, backup and restore support this file. Treat backups as
private because they may contain research questions, URLs and cited excerpts.

Saved [desktop workflows](DESKTOP.md) use the encrypted `data/workflows.db` vault.
Verification, backup and restore include this database when present. A backup
can retain a workflow after deletion, including literal text saved in its steps.

Run the following after important changes. The command prints the filenames
of new encrypted backups under data/. Run a drill before relying on them.

~~~powershell
.\.venv\Scripts\python.exe vault.py backup
.\.venv\Scripts\python.exe vault.py drill
~~~

The drill checks generated manual and automatic filenames. It restores
each candidate into a temporary directory, reopens the encrypted copy,
checks SQLite integrity and foreign keys, and reads the expected table.
It exits unsuccessfully if no candidates exist or any recovery fails.
Check the printed filenames for each database you need. A successful drill
cannot detect a missing backup or prove that the contents are up to date.

Keep an additional secure copy separate from the working drive. Each file
includes its own key wrapped with Windows user DPAPI. Recovery normally needs
the original Windows profile and computer. A backup alone cannot recover a
lost DPAPI profile. Check recovery before reinstalling or changing computers.

To restore, close the app. Keep the existing database safe by renaming it
to an unused name first. Put the encrypted backup in data/ with its original
filename. Automatic copies already in `data/automatic/` can be restored by
filename alone. Substitute a verified filename below. Restore refuses to overwrite a
database. Verify before starting the app.

~~~powershell
.\.venv\Scripts\python.exe vault.py restore memory.db.EXAMPLE.bak
.\.venv\Scripts\python.exe vault.py verify
~~~

## Scope and limits

The memory and document databases use AES-256-GCM with a fresh key and nonce
on each write. The application opens SQLite snapshots in RAM and publishes
verified encrypted files under a per-database lock. The database type is
authenticated. Ordinary SQLite viewers cannot read these files. Keep enough
RAM and disk space for multiple copies of the largest index. Writes rewrite
the full database. The two files are backed up independently.

This protects stored database contents, including keys, document filenames,
extracted text and embeddings. It does not hide file sizes or prevent deletion
or rollback. Processes running under the same Windows account may decrypt
the files. Workspace originals, .env, logs, operating system paging, older
copies and deleted disk blocks are outside this protection. Removing data
does not purge old backups. The data directory is excluded from Git.
