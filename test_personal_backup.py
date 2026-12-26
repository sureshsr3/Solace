"""Verify the personal backup wrapper using temporary owner and vault files."""
import secrets
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from laptop_backup import audit, auth, backup_and_check, vault
from conversations import Conversations
from memory import Memory


def main():
    with tempfile.TemporaryDirectory() as folder, patch("auth.secret", return_value=secrets.token_urlsafe(24)):
        root = Path(folder)
        audit.start(root / "audit.db")
        owner = auth.Owner(root / "owner.auth")
        owner.enroll()
        Memory(root / "memory.db").remember("tea", "Jasmine")
        Conversations(root).append("", 0, "local", "A sample question", "A sample answer")
        originals = {path: path.read_bytes() for path in (root / "memory.db", root / "conversations.db")}
        try:
            backup_and_check(root)
        except auth.Locked:
            pass
        else:
            raise AssertionError("Backup ran while locked")
        if list(root.glob("*.bak")):
            raise AssertionError("Unexpected backup before login")
        with auth.session((owner, owner.login())):
            backup_and_check(root)
            copies = list(root.glob("*.bak"))
            if len(copies) != 2:
                raise AssertionError("Missing backup")
            copies[0].write_bytes(b"simulated corruption")
            try:
                backup_and_check(root)
            except vault.VaultError:
                pass
            else:
                raise AssertionError("Damaged backup went unnoticed")
        if any(path.read_bytes() != data for path, data in originals.items()):
            raise AssertionError("A live test vault changed")
        print("Personal backup checks passed with a temporary owner.")


if __name__ == "__main__":
    main()
