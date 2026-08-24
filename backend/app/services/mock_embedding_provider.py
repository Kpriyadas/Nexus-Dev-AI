"""Local/mock embedding provider for development and tests.

Never calls an external service. Produces deterministic character
trigram bag vectors so lexically related texts score as similar and
the full RAG flow can run offline without OpenAI quota.
"""

from __future__ import annotations

import hashlib
import math

from app.core.config import settings
from app.services.embedding_provider import EmbeddingProvider


class MockEmbeddingProvider(EmbeddingProvider):
    def embed(self, texts: list[str]) -> list[list[float]]:
        dimensions = settings.embedding_dimensions
        return [self._vector(text, dimensions) for text in texts]

    @staticmethod
    def _vector(value: str, dimensions: int) -> list[float]:
        vec = [0.0] * dimensions
        lowered = value.lower()
        for token in lowered.split():
            padded = f"<{token}>"
            grams = {padded[i : i + 3] for i in range(len(padded) - 2)}
            for gram in grams:
                # Stable hash so vectors stay consistent across restarts.
                digest = hashlib.md5(gram.encode("utf-8")).digest()
                index = int.from_bytes(digest[:4], "big") % dimensions
                vec[index] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]
