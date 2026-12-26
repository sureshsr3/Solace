"""Session-only exact-request caching with per-key concurrent request sharing."""
import hashlib
import json
import re
import time
from collections import Counter, OrderedDict
from concurrent.futures import CancelledError
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event, Lock

from job_context import checkpoint
from privacy import sensitive

TTL = {"local": 300, "embedding": 1800, "summary": 120}
CURRENT = ContextVar("session_cache", default=None)
_FRESH = ContextVar("fresh_answer", default=False)
_DYNAMIC = re.compile(
    r"\b(?:now|today|tonight|tomorrow|yesterday|latest|current|currently|live|"
    r"weather|news|prices?|time|random|another|regenerate|fresh|again)\b", re.I
)


@contextmanager
def using_cache(cache, *, fresh=False):
    # Workers inherit only the explicitly supplied cache, never terminal credentials.
    token = CURRENT.set(cache)
    flag = _FRESH.set(fresh)
    try:
        yield
    finally:
        _FRESH.reset(flag)
        CURRENT.reset(token)


def invalidate():
    cache = CURRENT.get()
    if cache is not None:
        cache.clear()


def cached(kind, payload, compute, *, question=""):
    cache = CURRENT.get()
    if cache is None:
        return compute()
    if kind != "embedding" and (_FRESH.get() or _DYNAMIC.search(question) or sensitive(question)):
        return compute()
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if sensitive(raw):
        return compute()
    key = (kind, hashlib.sha256(raw.encode()).digest())
    return cache.resolve(key, compute)


class SessionCache:
    def __init__(self, *, clock=time.monotonic, limit=128, max_bytes=8 * 1024 * 1024):
        self.clock = clock
        self.limit = limit
        self.max_bytes = max_bytes
        self.size = 0
        self.entries = OrderedDict()
        # Fixed TTL per kind keeps insertion order equal to expiration order.
        # LRU reads only reorder entries, leaving these queues untouched.
        self.expiry = {kind: OrderedDict() for kind in TTL}
        self.pending = {}
        self.lock = Lock()
        self.closed = False
        self.hits = Counter()
        self.misses = Counter()
        self.evictions = 0

    def _expire(self):
        now = self.clock()
        for queue in self.expiry.values():
            while queue:
                key = next(iter(queue))
                if queue[key] > now:
                    break
                del queue[key]
                self.size -= len(self.entries.pop(key))

    def resolve(self, key, compute):
        kind = key[0]
        while True:
            checkpoint()
            with self.lock:
                if self.closed:
                    raise CancelledError()
                self._expire()
                if key in self.entries:
                    self.entries.move_to_end(key)
                    self.hits[kind] += 1
                    hit = self.entries[key]
                else:
                    hit = None
                    waiting = self.pending.get(key)
                    if waiting is None:
                        self.misses[kind] += 1
                        ticket = self.pending[key] = Event()
                        break
            if hit is not None:
                # Decode immutable bytes without holding up unrelated readers.
                return json.loads(hit)
            # A cancelled waiter must not interrupt another job's request.
            while not waiting.wait(0.1):
                checkpoint()
        try:
            result = compute()
            checkpoint()
            if kind == "embedding":
                eligible = bool(result)
            else:
                eligible = isinstance(result, str) and bool(result.strip()) and not sensitive(result)
            if eligible:
                data = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
                with self.lock:
                    # Clearing the cache revokes outstanding writers.
                    if self.pending.get(key) is ticket and len(data) <= self.max_bytes:
                        self.expiry[kind][key] = self.clock() + TTL[kind]
                        self.entries[key] = data
                        self.size += len(data)
                        while len(self.entries) > self.limit or self.size > self.max_bytes:
                            oldest, removed = self.entries.popitem(last=False)
                            del self.expiry[oldest[0]][oldest]
                            self.size -= len(removed)
                            self.evictions += 1
            return result
        finally:
            with self.lock:
                if self.pending.get(key) is ticket:
                    del self.pending[key]
                ticket.set()

    def clear(self, *, close=False):
        with self.lock:
            self.closed |= close
            self.entries.clear()
            for queue in self.expiry.values():
                queue.clear()
            self.size = 0
            for event in self.pending.values():
                event.set()
            self.pending.clear()

    def report(self):
        with self.lock:
            self._expire()
            lines = [f"Session cache: {len(self.entries)}/{self.limit} entries, "
                     f"{self.size} bytes, {self.evictions} evictions"]
            for kind, ttl in TTL.items():
                lines.append(f"{kind}: {self.hits[kind]} hits, {self.misses[kind]} misses, TTL {ttl}s")
            return "\n".join(lines)
