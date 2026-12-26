# Owner authentication

Open a private interactive PowerShell terminal in the project folder. Before
leaving the computer unattended, enroll the owner once.

~~~powershell
.\.venv\Scripts\python.exe main.py --setup
.\.venv\Scripts\python.exe main.py
~~~

Use a unique passphrase with at least 15 characters. Save it in your password
manager. Enter it only at the hidden prompts, never in chat or as a command
argument. Setup refuses to replace an existing owner. Until setup, the app
and vault maintenance commands refuse access, but a person who can run setup
under your Windows account could enroll first.

## Everyday use

- Type /lock at the main or search approval prompt. Signing in again starts a
  new session without pending approvals, chat history or cached memories.
- Five minutes waiting for a command or search approval locks the session.
  Press Enter to dismiss the previous prompt. Wait for the hidden passphrase
  prompt before typing the passphrase. The stale line is discarded.
- The timeout does not stop work already in progress or erase terminal
  scrollback. Lock Windows with Win+L when stepping away.
- Five consecutive failed sign-ins trigger a 60-second cooldown. Restarting
  the app does not clear it. Ctrl+C cancels a login.
- Change the passphrase using the command below. It requires the current
  passphrase. Other open sessions lock at their next input.

~~~powershell
.\.venv\Scripts\python.exe main.py --change-password
~~~

## Storage and recovery

A salted Argon2id verifier and failed-attempt state are stored in the
Windows-protected data/owner.auth file. Keep a secure copy of that file
after enrollment and each passphrase change. Database backups do not
include the owner file. There is no built-in forgotten-passphrase reset.
Protect your Windows profile and [database backups](STORAGE.md).

This single-owner gate covers the assistant and vault command-line entry
points. The passphrase does not derive the database encryption keys. Anyone
able to modify local code or replace owner files under the same Windows
account can bypass the gate. Use separate Windows accounts for other people.
