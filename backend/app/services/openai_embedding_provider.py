"""OpenAI embedding provider using the embeddings API in batches."""

from __future__ import annotations

from openai import OpenAI, OpenAIError

from app.core.config import settings
from app.core.logging import get_logger
from app.services.embedding_provider import EmbeddingProvider
from app.services.llm_provider import LLMProviderError

logger = get_logger(__name__)

_BATCH_SIZE = 64


class OpenAIEmbeddingProvider(EmbeddingProvider):
    def __init__(self, client: OpenAI | None = None) -> None:
        if not settings.openai_api_key:
            raise LLMProviderError("OPENAI_API_KEY is not configured")
        self._client = client or OpenAI(api_key=settings.openai_api_key)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        try:
            for i in range(0, len(texts), _BATCH_SIZE):
                batch = texts[i : i + _BATCH_SIZE]
                logger.info("Embedding generation started (batch of %d texts)", len(batch))
                response = self._client.embeddings.create(
                    model=settings.embedding_model,
                    input=batch,
                    dimensions=settings.embedding_dimensions,
                )
                vectors.extend(item.embedding for item in response.data)
                logger.info("Embedding generation completed for %d texts", len(batch))
        except OpenAIError as exc:
            raise LLMProviderError(
                f"Embedding provider unavailable: {exc.__class__.__name__}"
            ) from exc
        return vectors
