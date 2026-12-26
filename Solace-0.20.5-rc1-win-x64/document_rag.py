"""Local, explicitly indexed workspace documents. No cloud or tool calls."""
import hashlib
from heapq import nlargest
import security_audit as audit
from session_cache import invalidate
from http.client import HTTPException
import io
import json
from job_context import checkpoint, notice
import re
from vault import database
from pathlib import Path

from embedding_provider import EmbeddingProvider, cosine_similarity
from memory_retrieval import STOP_WORDS
from permissions import WORKSPACE, check_workspace
from privacy import check
from evidence import evidence_prompt, suspicious, WITHHELD


def words(text):
    return set(re.findall(r"[^\W_]+", text.casefold())) - STOP_WORDS - {
        "which", "where", "when", "how", "are", "does", "in", "of", "to",
        "for", "from", "according", "document", "documents", "say", "it", "was"
    }


def passages(name, content):
    if name.lower().endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted or len(reader.pages) > 300:
            raise ValueError("Use an unencrypted PDF of at most 300 pages.")
        pages = ((f"page {i}", page.extract_text()) for i, page in enumerate(reader.pages, 1))
    else:
        pages = [("", content.decode("utf-8-sig"))]

    for page, text in pages:
        check(text)
        if "\x00" in text:
            raise ValueError("Expected UTF-8 text.")
        start = 0
        line = 1
        while start < len(text):
            end = min(start + 900, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start + 700, end)
                if boundary > start:
                    end = boundary
            raw = text[start:end]
            chunk = raw.strip()
            if chunk:
                first_line = line + raw.count("\n", 0, len(raw) - len(raw.lstrip()))
                location = page or f"line {first_line}"
                yield location, chunk
            if end == len(text):
                break
            line += text.count("\n", start, end - 120)
            start = end - 120


class DocumentIndex:
    def __init__(self, workspace=WORKSPACE, db=None, embedder=None):
        self.workspace = Path(workspace)
        self.db = db or Path(__file__).parent / "data" / "documents.db"
        self.db.parent.mkdir(exist_ok=True, parents=True)
        self.embedder = embedder or EmbeddingProvider()
        with database(self.db, "documents", write=True) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS docs (
                name TEXT PRIMARY KEY COLLATE NOCASE, digest TEXT, chunks TEXT)""")

    def read(self, name):
        root = self.workspace
        check_workspace(root)
        path = root / name
        if (not name or name.startswith(".") or any(c in name for c in "/\\:")
                or not name.isprintable() or path.suffix.lower() not in {".txt", ".md", ".pdf"}
                or path.is_symlink()
                or path.is_junction() or not path.is_file()
                or path.resolve().parent != root.resolve() or path.stat().st_nlink != 1):
            raise ValueError("Choose a regular .txt, .md or .pdf file directly in workspace.")
        with path.open("rb") as source:
            content = source.read(10_000_001)
        if len(content) > 10_000_000:
            raise ValueError("File exceeds 10 MB.")
        return content

    @audit.tracked("document.index")
    def index(self, name):
        check(name)
        content = self.read(name)
        chunks = []
        for location, text in passages(name, content):
            if len(chunks) >= 500:
                raise ValueError("Split this document into smaller files (500 passage limit).")
            chunks.append({"location": location, "text": text})
        if not chunks:
            raise ValueError("No readable text. Scanned PDFs need OCR first.")
        mode = "hybrid"
        try:
            for offset in range(0, len(chunks), 16):
                batch = chunks[offset:offset + 16]
                vectors = self.embedder.embed(["search_document: " + c["text"] for c in batch])
                for chunk, vector in zip(batch, vectors, strict=True):
                    chunk["vector"] = vector
        except (OSError, HTTPException, RuntimeError, ValueError, KeyError, IndexError):
            mode = "keyword only, re-index with Ollama for semantic search"
            for chunk in chunks:
                chunk.pop("vector", None)
        with database(self.db, "documents", write=True) as conn:
            conn.execute("INSERT OR REPLACE INTO docs VALUES (?, ?, ?)",
                         (name, hashlib.sha256(content).hexdigest(), json.dumps(chunks)))
        invalidate()
        return f"Indexed {name} ({len(chunks)} passages, {mode})."

    def search(self, question):
        terms = words(question)
        if not terms:
            return []
        return nlargest(3, self._matches(question, terms), key=lambda hit: hit[0])

    def _matches(self, question, terms):
        vector = None
        attempted = False
        with database(self.db, "documents") as conn:
            for name, digest, data in conn.execute("SELECT * FROM docs ORDER BY name"):
                checkpoint()
                try:
                    if hashlib.sha256(self.read(name)).hexdigest() != digest:
                        raise ValueError("changed")
                except (OSError, ValueError):
                    notice(f"Skipped {name}: changed or unavailable. Re-index or unindex it.")
                    continue
                for chunk in json.loads(data):
                    if "vector" in chunk and not attempted:
                        attempted = True
                        try:
                            vector = self.embedder.embed(["search_query: " + question])[0]
                        except (OSError, HTTPException, RuntimeError, ValueError, KeyError, IndexError):
                            notice("Using keyword search. Embeddings unavailable.")
                    similarity = 0
                    if vector and len(vector) == len(chunk.get("vector", [])):
                        similarity = cosine_similarity(vector, chunk["vector"])
                    overlap = terms & words(chunk["text"])
                    if not overlap and similarity < 0.72:
                        continue
                    score = 0.55 * len(overlap) / len(terms) + 0.45 * similarity
                    yield score, name, chunk["location"], chunk["text"]

    @audit.tracked("document.unindex")
    def unindex(self, name):
        with database(self.db, "documents", write=True) as conn:
            removed = conn.execute("DELETE FROM docs WHERE name = ?", (name,)).rowcount > 0
        if removed:
            invalidate()
        return removed

    def list_names(self):
        with database(self.db, "documents") as conn:
            return [row[0] for row in conn.execute("SELECT name FROM docs ORDER BY name")]

    def command(self, line, local):
        parts = line.split(maxsplit=1)
        command = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        if command == "/docs":
            return "\n".join(self.list_names()) or "No indexed documents."
        if not arg:
            return f"Usage: {command} " + ("<filename>" if command in {"/index", "/unindex"} else "<question>")
        if command == "/index":
            return self.index(arg)
        if command == "/unindex":
            removed = self.unindex(arg)
            return "Removed from index. Original file unchanged." if removed else "Document not indexed."
        hits = self.search(arg)
        if not hits:
            return "No relevant indexed passages found. Use /docs to list documents."
        if command == "/ask-docs":
            hits = [hit for hit in hits if not suspicious(hit)]
            if not hits:
                return WITHHELD
        sources = [f"[{i}] {name}, {loc}" for i, (_, name, loc, _) in enumerate(hits, 1)]
        excerpts = "\n".join(f"{src}\n{ascii(hit[3])}" for src, hit in zip(sources, hits))
        if command == "/search-docs":
            return excerpts
        context = {str(i): hit[3] for i, hit in enumerate(hits, 1)}
        prompt = evidence_prompt(
            arg, context,
            "Answer only from the numbered passages. Cite supporting passages as [1], [2], etc."
        )
        try:
            answer = local.generate(prompt)
        except Exception:
            return "Local model unavailable. Matching passages:\n" + excerpts
        return answer + "\nRetrieved sources:\n" + "\n".join(sources)
