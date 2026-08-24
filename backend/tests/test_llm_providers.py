"""Unit tests for LLM provider selection and the Gemini provider.

Run from backend/: python -m tests.test_llm_providers
"""

from __future__ import annotations

import unittest
import unittest.mock

from app.core.config import settings
from app.services.gemini_provider import GeminiLLMProvider
from app.services.llm_provider import LLMProviderError
from app.services.llm_service import LLMService
from app.services.mock_provider import MockProvider
from app.services.openai_provider import OpenAIProvider


class ProviderRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._originals = (
            settings.llm_provider,
            settings.openai_api_key,
            settings.gemini_api_key,
        )
        # Keys must look configured so provider constructors succeed.
        settings.openai_api_key = "test-openai-key"
        settings.gemini_api_key = "test-gemini-key"

    def tearDown(self) -> None:
        (
            settings.llm_provider,
            settings.openai_api_key,
            settings.gemini_api_key,
        ) = self._originals

    def _route(self) -> object:
        return LLMService._build_provider()

    def test_mock_by_default(self) -> None:
        settings.llm_provider = "nonsense-value"
        self.assertIsInstance(self._route(), MockProvider)

    def test_openai_routing(self) -> None:
        settings.llm_provider = "openai"
        self.assertIsInstance(self._route(), OpenAIProvider)

    def test_gemini_routing(self) -> None:
        settings.llm_provider = "gemini"
        self.assertIsInstance(self._route(), GeminiLLMProvider)


class GeminiProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original_key = settings.gemini_api_key
        self._original_model = settings.gemini_model
        settings.gemini_api_key = "test-key"
        settings.gemini_model = "gemini-test"

    def tearDown(self) -> None:
        settings.gemini_api_key = self._original_key
        settings.gemini_model = self._original_model

    def test_missing_key_raises_configured_error(self) -> None:
        settings.gemini_api_key = ""
        with self.assertRaises(LLMProviderError):
            GeminiLLMProvider()

    def test_extracts_candidate_text(self) -> None:
        payload = {
            "candidates": [{"content": {"parts": [{"text": "  hello world  "}]}}],
        }
        with unittest.mock.patch("app.services.gemini_provider.httpx.post") as post:
            post.return_value.json.return_value = payload
            post.return_value.raise_for_status.return_value = None
            answer = GeminiLLMProvider().generate("question")
        self.assertEqual(answer, "hello world")

    def test_blocked_prompt_raises_provider_error(self) -> None:
        payload = {"promptFeedback": {"blockReason": "SAFETY"}}
        with unittest.mock.patch("app.services.gemini_provider.httpx.post") as post:
            post.return_value.json.return_value = payload
            post.return_value.raise_for_status.return_value = None
            with self.assertRaises(LLMProviderError):
                GeminiLLMProvider().generate("question")

    def test_empty_answer_raises_provider_error(self) -> None:
        payload = {"candidates": [{"content": {"parts": [{"text": ""}]}}]}
        with unittest.mock.patch("app.services.gemini_provider.httpx.post") as post:
            post.return_value.json.return_value = payload
            post.return_value.raise_for_status.return_value = None
            with self.assertRaises(LLMProviderError):
                GeminiLLMProvider().generate("question")


if __name__ == "__main__":
    unittest.main()
