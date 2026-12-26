import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from document_rag import DocumentIndex
from memory import Memory
from vault import VaultError, maintain, restore, unseal


class TestVault(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "memory.db"

    def legacy(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("CREATE TABLE memories (key TEXT UNIQUE, value TEXT, created_at TEXT, updated_at TEXT)")
            conn.execute("INSERT INTO memories VALUES ('topic','private example','a','b')")
        return self.path.read_bytes()

    def test_migrate_and_restore(self):
        original = self.legacy()
        with self.assertRaises(VaultError):
            Memory(self.path)
        maintain(self.path, "memory", "migrate")
        maintain(self.path, "memory", "migrate")
        backups = list(self.root.glob("*.bak"))
        self.assertEqual(len(backups), 1)
        for path in [self.path, backups[0]]:
            blob = path.read_bytes()
            self.assertNotIn(b"private example", blob)
            self.assertEqual(unseal(blob, "memory"), original)
        recovered = self.root / "restored.db"
        restore(backups[0], recovered, "memory")
        self.assertEqual(Memory(recovered).recall("topic"), "private example")
        with self.assertRaises(VaultError):
            restore(backups[0], self.path, "memory")

    def test_failed_publish_preserves_source(self):
        original = self.legacy()
        with patch("vault.os.replace", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                maintain(self.path, "memory", "migrate")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(len(list(self.root.glob("*.bak"))), 1)

    def test_tamper_or_wrong_kind_fails_closed(self):
        Memory(self.path).remember("project", "Orchard")
        blob = self.path.read_bytes()
        with self.assertRaises(VaultError):
            unseal(blob, "documents")
        for damaged in (blob[:-1], blob[:50], b"", blob[:-1] + bytes([blob[-1] ^ 1])):
            self.path.write_bytes(damaged)
            with self.assertRaises(VaultError):
                Memory(self.path)
            self.assertEqual(self.path.read_bytes(), damaged)

    def test_unavailable_profile_never_replaces_data(self):
        Memory(self.path).remember("topic", "Atlas")
        before = self.path.read_bytes()
        with patch("vault.win32crypt.CryptUnprotectData", side_effect=RuntimeError()):
            with self.assertRaises(VaultError):
                Memory(self.path)
        self.assertEqual(before, self.path.read_bytes())

    def test_documents_encrypted_and_searchable_after_restore(self):
        path = self.root / "documents.db"
        (self.root / "orchard.md").write_text("Atlas launches in April")
        embed = Mock()
        embed.embed.return_value = [[0.123456789, 0.5]]
        index = DocumentIndex(self.root, path, embed)
        index.index("orchard.md")
        maintain(path, "documents", "backup")
        for text in (b"orchard.md", b"Atlas launches", b"0.123456789", b"SQLite format"):
            self.assertNotIn(text, path.read_bytes())
        other = self.root / "copy.db"
        restore(next(self.root.glob("*.bak")), other, "documents")
        self.assertEqual(DocumentIndex(self.root, other, embed).search("Atlas")[0][1], "orchard.md")

    def test_sidecar_prevents_migration(self):
        original = self.legacy()
        (self.root / "memory.db-wal").touch()
        with self.assertRaises(VaultError):
            maintain(self.path, "memory", "migrate")
        self.assertEqual(self.path.read_bytes(), original)
