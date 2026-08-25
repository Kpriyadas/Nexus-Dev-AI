"""Embedding service wrapping the RAG embedder for the service layer."""

from __future__ import annotations

from app.rag.embedder import Embedder


class EmbeddingService:
    def __init__(self, embedder: Embedder | None = None) -> None:
        self._embedder = embedder or Embedder()

    def embed_chunks(self, texts: list[str]) -> list[list[float]]:
        return self._embedder.embed_texts(texts)

    def embed_question(self, question: str) -> list[float]:
        return self._embedder.embed_texts([question])[0]
