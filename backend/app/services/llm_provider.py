"""Provider abstraction for LLMs.

Keeping provider logic separate from business logic lets providers
change without rewriting the API layer.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class LLMProviderError(RuntimeError):
    """Application-level error for provider failures (no stack traces leak)."""


class LLMProvider(ABC):

    @abstractmethod
    def generate(self, message: str) -> str:
        """Generate a completion for the given prompt."""
        pass
