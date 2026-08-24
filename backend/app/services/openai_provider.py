"""OpenAI provider using the OpenAI Python SDK and the Responses API."""

from __future__ import annotations

from openai import OpenAI, OpenAIError

from app.core.config import settings
from app.services.llm_provider import LLMProvider, LLMProviderError


class OpenAIProvider(LLMProvider):
    def __init__(self, client: OpenAI | None = None) -> None:
        if not settings.openai_api_key:
            raise LLMProviderError("OPENAI_API_KEY is not configured")
        self._client = client or OpenAI(api_key=settings.openai_api_key)

    def generate(self, message: str) -> str:
        try:
            response = self._client.responses.create(
                model=settings.openai_model,
                input=message,
            )
            return response.output_text
        except OpenAIError as exc:
            raise LLMProviderError(f"LLM provider unavailable: {exc.__class__.__name__}") from exc
