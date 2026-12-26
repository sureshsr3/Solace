"""Daily encrypted recovery points for the databases registered in vault.TABLES."""
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from configuration import settings
import security_audit as audit
from vault import TABLES, VaultError, locked, publish, restore, unseal, verify


def today():
    return datetime.now(timezone.utc).strftime("%Y%m%d")


def folder(root):
    path = root / "automatic"
    if root.is_symlink() or root.is_junction() or path.is_symlink() or path.is_junction():
        raise VaultError("Linked backup folders are unsupported.")
    return path


def automatic_name(name, kind):
    return re.fullmatch(rf"{kind}\.db\.auto\.[0-9]{{8}}\.[a-f0-9]{{32}}\.bak", name) is not None


def checked(path, kind):
    if path.is_symlink() or not path.is_file():
        raise VaultError("Invalid backup path.")
    raw = unseal(path.read_bytes(), kind)
    verify(raw, kind)
    return raw


def snapshot(root, kind, day, config):
    source = root / (kind + ".db")
    with locked(source):
        directory = folder(root)
        directory.mkdir(exist_ok=True)
        copies = sorted((p for p in directory.iterdir() if automatic_name(p.name, kind)), reverse=True)
        for copy in copies:
            if copy.name.split(".")[3] == day:
                try:
                    checked(copy, kind)
                    return False
                except Exception:
                    audit.record("vault.verify", "failed")
        raw = checked(source, kind)
        if shutil.disk_usage(directory).free < source.stat().st_size + config.minimum_free_mib * 1024**2:
            raise VaultError("Insufficient backup space.")
        target = directory / f"{kind}.db.auto.{day}.{uuid4().hex}.bak"
        publish(target, source.read_bytes(), kind, raw, replace=False)
        # Count only recoverable generations. Keep damaged files for owner review.
        if len(copies) < config.backup_copies:
            return True
        retained = 1
        for copy in copies:
            if copy.name.split(".")[3] >= day:
                continue
            try:
                checked(copy, kind)
            except Exception:
                audit.record("vault.verify", "failed")
                continue
            if retained >= config.backup_copies:
                copy.unlink()
            else:
                retained += 1
        return True


def run_daily(root):
    config = settings()
    day = today()
    if config.backup_copies:
        for kind in TABLES:
            try:
                if (root / (kind + ".db")).exists() and snapshot(root, kind, day, config):
                    audit.record("vault.backup", "success")
            except Exception:
                audit.record("vault.backup", "failed")
                print(f"Automatic backup failed for {kind}. Check disk space and run vault.py verify.")
    return day


def drill(root):
    """Exercise the actual restore path without touching live databases."""
    directory = folder(root)
    failures = total = 0
    for kind in TABLES:
        for parent in (root, directory):
            for path in sorted(parent.glob(f"{kind}.db.*.bak")):
                if not (automatic_name(path.name, kind) if parent == directory else
                        re.fullmatch(rf"{kind}\.db\.[a-f0-9]{{32}}\.bak", path.name)):
                    continue
                total += 1
                try:
                    if path.is_symlink():
                        raise VaultError("Linked backup.")
                    with tempfile.TemporaryDirectory(dir=root) as tmp:
                        destination = Path(tmp) / (kind + ".db")
                        restore(path, destination, kind)
                        checked(destination, kind)
                except Exception:
                    failures += 1
                    print("FAILED", path.name)
                else:
                    print("Verified", path.name)
    if not total or failures:
        raise VaultError(f"Recovery drill failed. Found {total} backups, {failures} failed.")
    return total
