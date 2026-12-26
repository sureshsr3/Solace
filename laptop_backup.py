"""Owner-initiated local backup and recovery check."""
import os
from pathlib import Path
import sys

APP = Path(__file__).resolve().parent / "Solace-0.20.5-rc1-win-x64"
sys.path.insert(0, str(APP))
import auth
import security_audit as audit
import vault
import vault_backups


def backup_and_check(root):
    count = 0
    for kind in vault.TABLES:
        path = root / (kind + ".db")
        if path.is_symlink():
            raise vault.VaultError("Linked database.")
        if not path.exists():
            print(kind, "absent, skipped")
            continue
        if not auth.session_active():
            raise auth.Locked()
        audit.tracked("vault.backup")(vault.maintain)(path, kind, "backup")
        count += 1
    if not count:
        raise vault.VaultError("No databases found.")
    if not auth.session_active():
        raise auth.Locked()
    total = audit.tracked("vault.verify")(vault_backups.drill)(root)
    print(f"Created {count} local backups. Recovery verified for {total} backup files.")


if __name__ == "__main__":
    os.chdir(APP)
    audit.start()
    with auth.session(auth.authenticate()):
        try:
            backup_and_check(vault.DATA)
        except Exception as error:
            raise SystemExit(f"Backup check incomplete ({type(error).__name__}). "
                             "Keep existing files and review STORAGE.md.") from None
