"""Provider abstraction for embeddings.

Mirrors the LLM provider design: business logic depends on this
interface only, so providers can change without touching callers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.core.config import settings


class EmbeddingProvider(ABC):

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for a batch of texts."""
        pass


def build_embedding_provider() -> EmbeddingProvider:
    """Select the configured provider (EMBEDDING_PROVIDER env var).

    Concrete providers are imported lazily to avoid circular imports
    and to keep the OpenAI SDK optional for local/mock runs.
    """
    if settings.embedding_provider == "openai":
        from app.services.openai_embedding_provider import OpenAIEmbeddingProvider

        return OpenAIEmbeddingProvider()
    from app.services.mock_embedding_provider import MockEmbeddingProvider

    return MockEmbeddingProvider()
