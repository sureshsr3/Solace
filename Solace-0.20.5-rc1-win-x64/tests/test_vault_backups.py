import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import configuration
import vault_backups as backups
from memory import Memory
from vault import VaultError, maintain, restore


class TestBackups(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "memory.db"
        self.memory = Memory(self.source)
        self.memory.remember("sample", "private example")
        self.config = configuration.Settings("test", 11434, 120, 8000, 1, 2)
        self.enterContext(patch("vault_backups.settings", return_value=self.config))
        self.enterContext(patch("vault_backups.audit.record"))
        self.space = self.enterContext(patch("vault_backups.shutil.disk_usage"))
        self.space.return_value.free = 10**9

    def copies(self):
        return sorted((self.root / "automatic").glob("*.bak"))

    def run_day(self, day):
        with patch("vault_backups.today", return_value=day):
            backups.run_daily(self.root)

    def test_rotation_drill_and_restore(self):
        maintain(self.source, "memory", "backup")
        manual = next(self.root.glob("*.bak"))
        self.run_day("20261201")
        self.run_day("20261201")
        self.assertEqual(len(self.copies()), 1)
        self.run_day("20261202")
        self.memory.remember("sample", "new value")
        self.run_day("20261203")
        self.assertEqual(len(self.copies()), 2)
        first, last = self.copies()
        self.assertIn("20261202", first.name)
        self.assertNotIn(b"private example", first.read_bytes())
        original = self.source.read_bytes()
        self.assertEqual(backups.drill(self.root), 3)
        self.assertTrue(manual.exists())
        with self.assertRaises(VaultError):
            restore(first, self.source, "memory")
        self.assertEqual(self.source.read_bytes(), original)
        destination = self.root / "recovered.db"
        restore(first, destination, "memory")
        self.assertEqual(Memory(destination).recall("sample"), "private example")

    def test_corrupt_copy_repaired_without_overwrite(self):
        self.run_day("20261201")
        broken = self.copies()[0]
        broken.write_bytes(b"damaged")
        self.run_day("20261201")
        self.assertEqual(len(self.copies()), 2)
        with self.assertRaises(VaultError):
            backups.drill(self.root)
        self.assertEqual(broken.read_bytes(), b"damaged")

    def test_failed_backup_keeps_prior_generations(self):
        self.run_day("20261201")
        self.run_day("20261202")
        prior = self.copies()
        self.space.return_value.free = 0
        self.run_day("20261203")
        self.assertEqual(self.copies(), prior)
        self.space.return_value.free = 10**9
        self.source.write_bytes(b"unreadable")
        self.run_day("20261204")
        self.assertEqual(self.copies(), prior)
        self.assertEqual(backups.drill(self.root), 2)

    def test_reference_integrity(self):
        from vault import database
        with database(self.source, "memory", write=True) as db:
            db.execute("CREATE TABLE refs (parent INTEGER REFERENCES memories(id))")
            db.execute("INSERT INTO refs VALUES (9999)")
        self.run_day("20261201")
        self.assertFalse(self.copies())

    def test_disabled_and_empty(self):
        with patch("vault_backups.settings", return_value=replace(self.config, backup_copies=0)):
            self.run_day("20261201")
        self.assertFalse(self.copies())
        with self.assertRaises(VaultError):
            backups.drill(self.root)
