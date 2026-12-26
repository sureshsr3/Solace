from job_context import checkpoint, notice
from session_cache import CURRENT
from evidence import memory_prompt, WITHHELD
from memory_retrieval import tokenize
from memory_reranker import is_relevant, rerank, terms

from embedding_provider import (
    EmbeddingProvider,
    cosine_similarity
)


class SemanticMemory:

    def __init__(
        self,
        memory,
        embedder=None
    ):

        self.memory = memory

        self.embedder = (
            embedder if embedder is not None
            else EmbeddingProvider()
        )

        self.cache = {}


    def retrieve(
        self,
        query,
        limit=3,
        min_score=0.5,
        *,
        hybrid=False
    ):

        query = query.strip()

        if not query:
            return []

        records = {}
        values = {}

        for key in self.memory.list_keys():
            checkpoint()

            value = self.memory.recall(key)

            if value is not None:
                values[key] = value
                records[key] = (
                    f"{key.replace('_', ' ')}: {value}"
                )

        # Remove stale and deleted memories from cache
        self.cache = {
            key: entry
            for key, entry in self.cache.items()
            if key in records
            and entry["text"] == records[key]
        }

        if not records:
            return []

        try:
            scores = self._semantic_scores(query, records)
        except (OSError, RuntimeError, ValueError, KeyError, IndexError):
            if not hybrid:
                raise
            notice("[Embeddings unavailable. Using keyword search.]")
            scores = {}

        words = tokenize(query) if hybrid else set()
        query_terms = terms(query) if hybrid else set()
        results = []
        for key, text in records.items():
            similarity = scores.get(key, 0.0)
            keyword = 0.0
            if words:
                key_words = tokenize(key)
                value_words = tokenize(values[key])
                keyword = max(
                    len(words & key_words) / max(1, len(key_words)),
                    len(words & value_words) / max(1, len(value_words))
                )

            # Include alias-only field matches even when embeddings are offline.
            if similarity < min_score and not keyword and not (
                hybrid and (query_terms & terms(key)) - {"favorite"}
            ):
                continue

            item = {"key": key, "text": text, "score": similarity}
            if hybrid:
                # Rank the union before truncating so keyword hits can re-enter.
                item["semantic_score"] = scores.get(key)
                item["keyword_score"] = keyword
                item["score"] = (
                    0.7 * max(0.0, similarity) + 0.3 * keyword
                    if scores else keyword
                )
            results.append(item)

        if hybrid:
            rerank(query_terms, results)
            results = [
                item for item in results
                if is_relevant(item, query_terms, values[item["key"]])
            ]
        else:
            results.sort(key=lambda item: item["score"], reverse=True)
        return results[:limit]

    def _semantic_scores(self, query, records):
        # In a signed-in session the provider owns expiration and invalidation.
        vectors_by_key = {} if CURRENT.get() is not None else self.cache
        # Embed only new or updated memories
        missing = [
            key for key in records
            if key not in vectors_by_key
        ]

        for start in range(0, len(missing), 16):

            batch = missing[start:start + 16]

            texts = [
                "search_document: " + records[key]
                for key in batch
            ]

            vectors = self.embedder.embed(texts)

            for key, vector in zip(
                batch, vectors, strict=True
            ):

                vectors_by_key[key] = {
                    "text": records[key],
                    "vector": vector
                }

        # Embed the current question
        query_vector = self.embedder.embed([
            "search_query: " + query
        ])[0]

        return {
            key: cosine_similarity(query_vector, entry["vector"])
            for key, entry in vectors_by_key.items()
        }


    def ask_local(self, question, local_provider):

        try:
            memories = self.retrieve(question, hybrid=True)

        except Exception as error:

            notice(
                "[Semantic retrieval unavailable:",
                type(error).__name__ + "]"
            )

            # Offline keyword search already runs inside retrieve. Never
            # send unfiltered memories if retrieval or ranking itself fails.
            return "Memory retrieval unavailable."

        if not memories:
            return "No relevant saved memories found."

        prompt = memory_prompt(question, memories)
        if prompt is None:
            return WITHHELD
        return local_provider.generate(prompt)
