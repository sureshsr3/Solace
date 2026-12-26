# Ask questions about local files

Place a UTF-8 text or Markdown file, or a text-based PDF, directly in
`workspace`. Start Ollama with `nomic-embed-text` and `qwen2.5:3b` available.
On a fresh assistant installation, install the PDF dependency with
`python -m pip install -r requirements-docs.txt`. Run `python main.py`.

Try these commands with your own filename. Spaces need no quotes.

```text
/index team plan.pdf
/docs
/search-docs launch date
/ask-docs When is the launch scheduled?
/unindex team plan.pdf
```

Use the explicit document commands to keep questions local. Ordinary chat
can still route to Gemini. The assistant searches across all indexed files.
Compare the numbered sources against the originals before relying on an
answer. Text locations indicate the first line of the retrieved passage.
PDF pages count from 1, including cover pages. Scanned pages need OCR first.

The index stores extracted text and available embeddings in the [encrypted database](STORAGE.md)
`data/documents.db`. The [privacy filter](PRIVACY.md) can reject a file
before indexing. Changed or missing files are skipped, but their old
passages remain stored until you re-index or unindex. Removing an index
entry leaves the original file alone. If embedding was unavailable during
indexing, run /index again with Ollama running to enable semantic search.

Limits per file are 10 MB, 300 PDF pages and 500 overlapping passages.
Encrypted PDFs, hidden names, subfolders and links are excluded.
