"""LLM service: selects the configured provider behind one interface."""

from __future__ import annotations

from functools import lru_cache

from app.core.config import settings
from app.core.logging import get_logger
from app.services.llm_provider import LLMProvider
from app.services.mock_provider import MockProvider

logger = get_logger(__name__)


@lru_cache(maxsize=1)
def get_llm_service() -> "LLMService":
    return LLMService()


class LLMService:
    """Business-logic entry point; hides which provider is in use."""

    def __init__(self) -> None:
        self._provider = self._build_provider()
        logger.info("LLM service initialized with provider=%s", settings.llm_provider)

    @staticmethod
    def _build_provider() -> LLMProvider:
        if settings.llm_provider == "openai":
            from app.services.openai_provider import OpenAIProvider

            return OpenAIProvider()
        if settings.llm_provider == "gemini":
            from app.services.gemini_provider import GeminiLLMProvider

            return GeminiLLMProvider()
        return MockProvider()

    def generate(self, prompt: str) -> str:
        logger.info("LLM request started (prompt %d chars)", len(prompt))
        answer = self._provider.generate(prompt)
        logger.info("LLM request completed")
        return answer
