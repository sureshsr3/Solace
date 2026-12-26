import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch

from document_rag import DocumentIndex
from session_cache import SessionCache


class TestScaling(unittest.TestCase):
    def test_mixed_expiration_independent_of_lru(self):
        now = 0
        cache = SessionCache(clock=lambda: now)
        cache.resolve(("local", 1), lambda: "first")
        cache.resolve(("embedding", 1), lambda: [[1]])
        now = 100
        cache.resolve(("local", 2), lambda: "second")
        cache.resolve(("summary", 3), lambda: "short")
        cache.resolve(("local", 1), self.fail)
        for now, expected in [(220, 3), (300, 2), (400, 1), (1800, 0)]:
            cache.report()
            self.assertEqual(len(cache.entries), expected)
            self.assertEqual(cache.size, sum(map(len, cache.entries.values())))
            self.assertEqual(sum(map(len, cache.expiry.values())), expected)
        self.assertEqual(cache.evictions, 0)

    def test_concurrent_evictions_and_clear(self):
        cache = SessionCache(limit=12, max_bytes=64)
        barrier = Barrier(8, timeout=10)

        def writer(worker):
            barrier.wait()
            for step in range(300):
                i = (worker + step) % 60
                if worker == 0 and step % 50 == 0:
                    cache.clear()
                result = cache.resolve(("embedding", i), lambda: [[i]])
                self.assertEqual(result, [[i]])
                result[0][0] = -1

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(writer, range(8)))
        self.assertGreater(cache.evictions, 0)
        self.assertFalse(cache.pending)
        self.assertLessEqual(cache.size, 64)
        self.assertLessEqual(len(cache.entries), 12)
        self.assertEqual(set(cache.entries), set(cache.expiry["embedding"]))
        cache.clear()
        self.assertFalse(any(cache.expiry.values()))

    def test_decode_does_not_block_unrelated_operations(self):
        cache = SessionCache()
        key = ("embedding", 1)
        cache.resolve(key, lambda: [[1]])
        decoding, release = Event(), Event()

        def slow_decode(data):
            decoding.set()
            self.assertTrue(release.wait(5))
            return [[1]]

        with ThreadPoolExecutor(max_workers=2) as pool, patch("session_cache.json.loads", slow_decode):
            hit = pool.submit(cache.resolve, key, self.fail)
            try:
                self.assertTrue(decoding.wait(2))
                self.assertEqual(pool.submit(cache.resolve, ("embedding", 2), lambda: [[2]]).result(2), [[2]])
            finally:
                release.set()
            self.assertEqual(hit.result(2), [[1]])

    def test_best_three_keep_original_tie_order(self):
        hits = [(i % 19, str(i), "line", "sample") for i in range(10000)]
        with patch.object(DocumentIndex, "_matches", return_value=iter(hits)):
            index = object.__new__(DocumentIndex)
            self.assertEqual(index.search("orchard"), sorted(hits, key=lambda h: -h[0])[:3])
