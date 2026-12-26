import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from document_rag import DocumentIndex


def sample_pdf(path):
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 14 Tf 50 700 Td (Atlas launches in April.) Tj ET")
    page.replace_contents(stream)
    writer.write(path)


class TestDocuments(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "index.db"
        self.embed = Mock()
        self.embed.embed.side_effect = RuntimeError("offline")
        self.docs = DocumentIndex(self.root, self.db, self.embed)
        self.local = Mock()
        self.file = self.root / "team plan.md"
        self.file.write_text("Atlas launches in April.", encoding="utf8")

    def run_cmd(self, command):
        return self.docs.command(command, self.local)

    def test_persist_reindex_and_remove(self):
        self.run_cmd("/index team plan.md")
        self.docs = DocumentIndex(self.root, self.db, self.embed)
        self.assertIn("team plan.md, line 1", self.run_cmd("/search-docs Atlas"))
        self.file.write_text("Atlas launches in June.")
        self.assertFalse(self.docs.search("Atlas"))
        self.run_cmd("/index team plan.md")
        self.assertIn("June", self.run_cmd("/search-docs Atlas"))
        self.run_cmd("/unindex team plan.md")
        self.assertTrue(self.file.exists())
        self.assertFalse(self.docs.search("Atlas"))

    def test_pdf_page(self):
        sample_pdf(self.root / "plan.pdf")
        self.run_cmd("/index plan.pdf")
        self.local.generate.return_value = "April [1]"
        answer = self.run_cmd("/ask-docs When does Atlas launch?")
        self.assertIn("[1] plan.pdf, page 2", answer)
        self.assertIn("Atlas launches in April", self.local.generate.call_args.args[0])

    def test_skip_unrelated_and_deleted(self):
        self.run_cmd("/index team plan.md")
        self.run_cmd("/ask-docs astronomy")
        self.file.unlink()
        self.run_cmd("/ask-docs Atlas")
        self.local.generate.assert_not_called()

    def test_restrict_paths(self):
        for name in ["../team plan.md", ".secret.txt", "index.db", str(self.file), "a:b.txt"]:
            with self.assertRaises(ValueError):
                self.docs.index(name)

    def test_semantic_only_and_local_failure(self):
        self.embed.embed.side_effect = lambda texts: [[1, 0] for _ in texts]
        self.run_cmd("/index team plan.md")
        self.local.generate.side_effect = RuntimeError()
        self.assertIn("April", self.run_cmd("/ask-docs release schedule"))

    def test_long_text_and_no_generation_for_search(self):
        (self.root / "guide.txt").write_text("intro\n" * 300 + "zebra")
        self.run_cmd("/index guide.txt")
        self.assertIn("zebra", self.run_cmd("/search-docs zebra"))
        self.local.generate.assert_not_called()
