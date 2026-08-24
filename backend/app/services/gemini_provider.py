"""Gemini provider using the Google Generative Language REST API.

Uses httpx directly so the OpenAI-style provider abstraction stays in
place without adding an extra SDK dependency.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.services.llm_provider import LLMProvider, LLMProviderError

_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
_TIMEOUT_SECONDS = 60.0


class GeminiLLMProvider(LLMProvider):
    def __init__(self) -> None:
        if not settings.gemini_api_key:
            raise LLMProviderError("GEMINI_API_KEY is not configured")
        self._api_key = settings.gemini_api_key

    def generate(self, message: str) -> str:
        url = f"{_API_BASE}/{settings.gemini_model}:generateContent"
        headers = {"x-goog-api-key": self._api_key}
        payload = {"contents": [{"parts": [{"text": message}]}]}
        try:
            response = httpx.post(url, json=payload, headers=headers, timeout=_TIMEOUT_SECONDS)
            response.raise_for_status()
            return self._extract_text(response.json())
        except httpx.HTTPStatusError as exc:
            raise LLMProviderError(
                f"Gemini request failed with status {exc.response.status_code}"
            ) from exc
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(
                f"LLM provider unavailable: {exc.__class__.__name__}"
            ) from exc

    @staticmethod
    def _extract_text(data: dict) -> str:
        """Pull the first candidate's text; fail loudly on blocked/empty output."""
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise LLMProviderError(f"Gemini returned no answer ({reason})")
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            raise LLMProviderError("Gemini returned an empty answer")
        return text
