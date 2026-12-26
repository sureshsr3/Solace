"""Offline stress checks using synthetic cache keys and a disposable document vault."""
import hashlib
import json
import tempfile
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from threading import Barrier
from time import perf_counter

from document_rag import DocumentIndex
from session_cache import SessionCache
from vault import database


def cache_trial(capacity, workers, iterations):
    cache = SessionCache(limit=capacity)
    keys = [("embedding", i) for i in range(capacity)]
    for i, key in enumerate(keys):
        cache.resolve(key, lambda: [[i]])
    barrier = Barrier(workers + 1, timeout=30)

    def unexpected():
        raise RuntimeError("Unexpected cache miss")

    def read(offset):
        barrier.wait()
        for step in range(iterations):
            i = (step + offset) % capacity
            if cache.resolve(keys[i], unexpected) != [[i]]:
                raise RuntimeError("Incorrect cache result")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(read, n) for n in range(workers)]
        start = perf_counter()
        barrier.wait()
        for job in jobs:
            job.result()
        elapsed = perf_counter() - start
    if cache.hits["embedding"] != iterations * workers or cache.pending:
        raise RuntimeError("Incomplete concurrent work")
    return iterations * workers / elapsed


def documents():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        index = DocumentIndex(root, root / "documents.db")
        with database(index.db, "documents", write=True) as db:
            for n in range(40):
                name = f"sample{n:02}.txt"
                chunks = [{"location": str(i), "text": f"orchard sample {n} passage {i}"}
                          for i in range(250)]
                content = "\n".join(c["text"] for c in chunks).encode()
                (root / name).write_bytes(content)
                db.execute("INSERT INTO docs VALUES (?, ?, ?)",
                           (name, hashlib.sha256(content).hexdigest(), json.dumps(chunks)))
        tracemalloc.start()
        try:
            hits = index.search("orchard")
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        if [(h[1], h[2]) for h in hits] != [("sample00.txt", str(i)) for i in range(3)]:
            raise RuntimeError("Unstable document ranking")
        return peak / 1024**2


if __name__ == "__main__":
    for size in (128, 1024):
        rate = median(cache_trial(size, 8, 2000) for _ in range(3))
        print(f"{size} entries, 8 readers, median {rate:,.0f} cache hits/s")
    print(f"10,000 matching passages, peak Python allocations {documents():.2f} MiB")
