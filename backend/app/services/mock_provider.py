"""Local/mock provider for development and tests.

Never calls an external service; returns a deterministic answer that
echoes the retrieved context so the RAG flow can be exercised offline.
"""

from __future__ import annotations

from app.services.llm_provider import LLMProvider


class MockProvider(LLMProvider):
    def generate(self, message: str) -> str:
        context_marker = "REPOSITORY CONTEXT"
        question_marker = "USER QUESTION"

        if context_marker in message and question_marker in message:
            question = message.split(question_marker, 1)[1].strip()
            sources: list[str] = []
            for line in message.splitlines():
                stripped = line.strip()
                if stripped.startswith("File: ") and stripped.endswith(":"):
                    sources.append(stripped.removeprefix("File: ").removesuffix(":"))
            if sources:
                cited = ", ".join(dict.fromkeys(sources))
                return (
                    f"[mock] Based on the repository context, the most relevant code "
                    f"for your question is in: {cited}. Question was: {question}"
                )
            return (
                "[mock] The provided repository context does not contain enough "
                f"information to answer: {question}"
            )

        return "[mock] Nexus Dev AI is running with the local mock provider."
