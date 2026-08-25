"""End-to-end test of the complete user-facing RAG flow through HTTP.

register repository -> ingest (fake embeddings) -> POST /api/chat ->
answer + file/line source references, exactly as the React UI consumes it.

Uses FastAPI TestClient with a deterministic fake embedder and the mock
LLM provider, so no OpenAI quota or network access is required.

Run from backend/: python -m tests.test_chat_flow

Skipped automatically when the database is unreachable.
"""

from __future__ import annotations

import math
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine, get_session
from app.main import app
from app.models import CodeChunk, Repository
from app.rag.embedder import Embedder
from app.services.llm_service import get_llm_service

EMBEDDING_DIMENSIONS = 1536


def _fake_vector(value: str) -> list[float]:
    """Deterministic trigram bag embedding; similar words align dims."""
    vec = [0.0] * EMBEDDING_DIMENSIONS
    lowered = value.lower()
    for token in lowered.split():
        padded = f"<{token}>"
        grams = {padded[i : i + 3] for i in range(len(padded) - 2)}
        for gram in grams:
            index = hash(gram) % EMBEDDING_DIMENSIONS
            vec[index] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _db_available() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@unittest.skipUnless(_db_available(), "PostgreSQL is not reachable")
class ChatFlowTests(unittest.TestCase):
    """Full flow: API -> services -> retrieval -> prompt -> LLM -> sources."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "flow-repo"
        (self.root / "src").mkdir(parents=True)
        (self.root / "src" / "jwt.ts").write_text(
            "export function validateJwt(token: string): boolean {\n"
            "  const parts = token.split('.');\n"
            "  return verifySignature(parts[2]);\n"
            "}\n"
        )
        (self.root / "src" / "payments.ts").write_text(
            "export async function chargeCard(amount: number) {\n"
            "  return billing.charge(amount);\n"
            "}\n"
        )

        self._patcher = unittest.mock.patch.object(
            Embedder, "embed_texts", lambda self, texts: [_fake_vector(t) for t in texts]
        )
        self._patcher.start()

        # Keep the flow tests offline/deterministic: mock LLM even when
        # backend/.env selects a real provider (e.g. LLM_PROVIDER=gemini).
        self._provider_patcher = unittest.mock.patch.object(settings, "llm_provider", "mock")
        self._provider_patcher.start()
        get_llm_service.cache_clear()

        self.client = TestClient(app)

        response = self.client.post(
            "/api/repositories",
            json={"name": "flow-test", "path": str(self.root)},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.repository_id = body["id"]
        self.assertEqual(body["status"], "pending")

    def tearDown(self) -> None:
        self._patcher.stop()
        self._provider_patcher.stop()
        get_llm_service.cache_clear()
        with get_session() as session:
            session.query(CodeChunk).filter(
                CodeChunk.repository_id == self.repository_id
            ).delete()
            repo = session.get(Repository, self.repository_id)
            if repo is not None:
                session.delete(repo)
        self._tmp.cleanup()

    def _ingest(self) -> dict:
        response = self.client.post(f"/api/repositories/{self.repository_id}/ingest")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_full_flow_returns_answer_with_source_references(self) -> None:
        result = self._ingest()
        self.assertEqual(result["files_discovered"], 2)
        self.assertEqual(result["chunks_created"], 2)
        self.assertEqual(result["status"], "ready")

        response = self.client.post(
            "/api/chat",
            json={
                "message": "where is validateJwt token signature verification implemented?",
                "repository_id": self.repository_id,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()

        # Answer generated from the retrieved context.
        self.assertTrue(body["answer"].strip())

        # Source references carry file path + line ranges.
        self.assertGreaterEqual(len(body["sources"]), 1)
        top = body["sources"][0]
        self.assertEqual(top["file_path"], "src/jwt.ts")
        self.assertEqual(top["start_line"], 1)
        self.assertEqual(top["end_line"], 4)
        self.assertIsNotNone(top["score"])

    def test_chat_without_repository_id_uses_single_registered_repo(self) -> None:
        self._ingest()
        with get_session() as session:
            total = session.query(Repository).count()
        response = self.client.post(
            "/api/chat",
            json={"message": "where is chargeCard billing implemented?"},
        )
        if total == 1:
            # Our repository is the only one: auto-resolution must pick it.
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertTrue(body["answer"].strip())
            self.assertIn("payments.ts", [s["file_path"] for s in body["sources"]])
        else:
            # Shared dev database holds other repositories: the API must
            # refuse to guess instead of silently answering from the wrong repo.
            self.assertEqual(response.status_code, 404)

    def test_uningested_repository_reports_missing_ingestion(self) -> None:
        # Registered but never ingested: the API must say so explicitly.
        response = self.client.post(
            "/api/chat",
            json={
                "message": "where is authentication implemented?",
                "repository_id": self.repository_id,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("no ingested content", body["answer"])
        self.assertIn("pending", body["answer"])
        self.assertEqual(body["sources"], [])

    def test_unknown_repository_returns_404(self) -> None:
        response = self.client.post(
            "/api/chat",
            json={
                "message": "anything",
                "repository_id": "00000000-0000-0000-0000-000000000000",
            },
        )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
