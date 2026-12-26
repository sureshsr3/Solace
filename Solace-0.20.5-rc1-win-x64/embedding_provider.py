import json
import math
import http.client
import configuration
from job_context import interruptible
from session_cache import cached
from recovery import SERVICES, ServiceError


class EmbeddingProvider:

    def __init__(self):
        self.model = configuration.EMBED_MODEL

    def embed(self, texts):

        if not texts:
            return []

        payload = {
            "model": self.model,
            "input": texts,
            "truncate": False
        }

        return cached("embedding", payload, lambda: SERVICES["embedding"].call(
            lambda: self._request(payload)))

    def _request(self, payload):
        connection = http.client.HTTPConnection(
            configuration.HOST,
            configuration.settings().ollama_port,
            timeout=configuration.settings().timeout
        )

        with interruptible(connection):

            connection.request(
                "POST",
                "/api/embed",
                body=json.dumps(payload),
                headers={
                    "Content-Type": "application/json"
                }
            )

            response = connection.getresponse()

            if response.status != 200:
                raise ServiceError(response)

            data = json.loads(response.read())
            vectors = data["embeddings"]

            if len(vectors) != len(payload["input"]):
                raise ValueError("Invalid embedding count")

            for vector in vectors:

                if not vector or not all(
                    math.isfinite(x) for x in vector
                ):
                    raise ValueError("Invalid embedding")

            return vectors




def cosine_similarity(a, b):

    if not a or len(a) != len(b):
        raise ValueError("Vector dimension mismatch")

    dot_product = sum(
        x * y for x, y in zip(a, b)
    )

    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)
