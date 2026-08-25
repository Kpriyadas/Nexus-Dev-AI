"""Embedding generation for code chunks and questions.

Delegates to the configured EmbeddingProvider (mock or OpenAI) so the
RAG pipeline works locally without external services.
"""

from __future__ import annotations

from app.services.embedding_provider import EmbeddingProvider, build_embedding_provider


class Embedder:
    def __init__(self, provider: EmbeddingProvider | None = None) -> None:
        self._provider = provider or build_embedding_provider()

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for a batch of texts."""
        if not texts:
            return []
        return self._provider.embed(texts)
