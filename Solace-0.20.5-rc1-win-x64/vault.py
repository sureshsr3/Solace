"""Windows-only encrypted SQLite snapshots. No plaintext SQLite files on normal opens."""
import argparse
import msvcrt
import os
import sqlite3
import struct
import tempfile
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

import win32crypt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"PAI-v1\0"
DATA = Path(__file__).resolve().parent / "data"
TABLES = {"memory": "memories", "documents": "docs", "conversations": "turns",
          "workflows": "workflows", "research": "reports", "skills": "revisions",
          "learning": "preferences"}


class VaultError(RuntimeError):
    pass


def seal(raw, kind):
    key = AESGCM.generate_key(bit_length=256)
    wrapped = win32crypt.CryptProtectData(key, None, None, None, None, 1)
    header = MAGIC + struct.pack(">I", len(wrapped)) + wrapped
    nonce = os.urandom(12)
    return header + nonce + AESGCM(key).encrypt(nonce, raw, header + kind.encode())


def unseal(blob, kind):
    if blob.startswith(b"SQLite format 3\0"):
        raise VaultError("Plaintext database. Close the assistant and run python vault.py migrate.")
    try:
        if not blob.startswith(MAGIC):
            raise ValueError
        start = len(MAGIC) + 4
        size = struct.unpack(">I", blob[len(MAGIC):start])[0]
        if not 1 <= size <= 65536:
            raise ValueError
        end = start + size
        key = win32crypt.CryptUnprotectData(blob[start:end], None, None, None, 1)[1]
        return AESGCM(key).decrypt(blob[end:end+12], blob[end+12:], blob[:end] + kind.encode())
    except Exception as error:
        raise VaultError("Cannot unlock database. Check Windows profile or restore a verified backup.") from error


@contextmanager
def locked(path, *, wait=True):
    if path.is_symlink() or path.parent.is_symlink() or path.parent.is_junction():
        raise VaultError("Linked database paths are unsupported.")
    with open(str(path) + ".lock", "a+b") as handle:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
        try:
            if any(Path(str(path) + ext).exists() for ext in ("-wal", "-journal", "-shm")):
                raise VaultError("SQLite sidecars found. Close old clients and recover SQLite before migration.")
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def publish(path, blob, kind, raw, *, replace):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        with staged.open("wb") as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
        if unseal(staged.read_bytes(), kind) != raw:
            raise VaultError("Encrypted snapshot verification failed.")
        if replace:
            os.replace(staged, path)
        else:
            staged.rename(path)  # Windows refuses to overwrite an existing destination.
    finally:
        staged.unlink(missing_ok=True)


def load(conn, raw):
    if raw is not None:
        conn.deserialize(raw)
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")


@contextmanager
def database(path, kind, *, write=False):
    path = Path(path)
    with closing(sqlite3.connect(":memory:")) as conn:
        with locked(path):
            if not path.exists() and not write:
                raise VaultError("Missing database.")
            raw = unseal(path.read_bytes(), kind) if path.exists() else None
            load(conn, raw)
            if write:
                with conn:
                    yield conn
                updated = conn.serialize()
                if updated != raw:
                    publish(path, seal(updated, kind), kind, updated, replace=raw is not None)
                return
        # A read-only snapshot needs no lock during local model inference.
        conn.execute("PRAGMA query_only=ON")
        yield conn


def verify(raw, kind):
    with closing(sqlite3.connect(":memory:")) as conn:
        load(conn, raw)
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise VaultError("SQLite integrity check failed.")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise VaultError("SQLite reference check failed.")
        return conn.execute(f"SELECT count(*) FROM {TABLES[kind]}").fetchone()[0]


def maintain(path, kind, action):
    with locked(path):
        original = path.read_bytes()
        legacy = original.startswith(b"SQLite format 3\0")
        if legacy and action == "migrate":
            if original[18:20] != b"\x01\x01":
                raise VaultError("Only closed rollback-journal SQLite files can be migrated.")
            raw = original
        else:
            raw = unseal(original, kind)
        count = verify(raw, kind)
        if action == "backup" or (action == "migrate" and legacy):
            backup = path.with_name(f"{path.name}.{uuid.uuid4().hex}.bak")
            publish(backup, seal(raw, kind), kind, raw, replace=False)
            print("Encrypted backup:", backup.name)
        if legacy:
            if path.read_bytes() != original:
                raise VaultError("Source changed. Close other clients before retrying.")
            publish(path, seal(raw, kind), kind, raw, replace=True)
        if unseal(path.read_bytes(), kind) != raw:
            raise VaultError("Snapshot differs from source.")
        print(f"{kind}: verified {count} rows")


def restore(backup, destination, kind):
    """Restore only to an unused path. Never overwrite a live database."""
    with locked(destination):
        if destination.exists():
            raise VaultError("Destination exists. Preserve it elsewhere before restoring.")
        blob = backup.read_bytes()
        raw = unseal(blob, kind)
        verify(raw, kind)
        publish(destination, blob, kind, raw, replace=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["migrate", "verify", "backup", "restore", "drill"])
    parser.add_argument("backup", nargs="?")
    args = parser.parse_args()
    import security_audit as audit
    from auth import authenticate
    audit.start()
    authenticate()
    import vault_backups
    if args.action == "drill":
        try:
            audit.tracked("vault.verify")(vault_backups.drill)(DATA)
        except vault_backups.VaultError as error:
            raise SystemExit(str(error)) from None
    elif args.action == "restore":
        name = args.backup or ""
        kind = name.split(".")[0]
        if kind not in TABLES or Path(name).name != name or not name.endswith(".bak"):
            parser.error("Supply a backup filename from data/")
        backup = DATA / name
        if vault_backups.automatic_name(name, kind) and not backup.exists():
            backup = vault_backups.folder(DATA) / name
        if backup.is_symlink() or not backup.is_file():
            parser.error("Backup missing or linked.")
        audit.tracked("vault.restore")(restore)(backup, DATA / (kind + ".db"), kind)
    else:
        for kind in TABLES:
            path = DATA / (kind + ".db")
            if path.exists():
                audit.tracked("vault." + args.action)(maintain)(path, kind, args.action)
            else:
                print(f"{kind}: no database")
