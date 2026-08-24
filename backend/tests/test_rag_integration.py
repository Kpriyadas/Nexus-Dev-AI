"""RAG integration test against the real PostgreSQL + pgvector database.

Uses a deterministic hash-based fake embedder so the pipeline
(ingest -> vector storage -> semantic retrieval) is verifiable without
OpenAI quota or network access.

Run from backend/: python -m tests.test_rag_integration

Skipped automatically when the database is unreachable.
"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import text

from app.core.database import engine, get_session
from app.models import CodeChunk, Repository
from app.rag.embedder import Embedder
from app.rag.retriever import Retriever
from app.services.embedding_service import EmbeddingService
from app.services.ingestion_service import IngestionService, ZeroSupportedFilesError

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


class FakeEmbeddingService(EmbeddingService):
    def embed_chunks(self, texts: list[str]) -> list[list[float]]:
        return [_fake_vector(t) for t in texts]

    def embed_question(self, question: str) -> list[float]:
        return _fake_vector(question)


def _db_available() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@unittest.skipUnless(_db_available(), "PostgreSQL is not reachable")
class RagIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "demo-repo"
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

        self.ingestion = IngestionService(embedding_service=FakeEmbeddingService())

        with get_session() as session:
            repository = Repository(name="it-demo", path=str(self.root), status="pending")
            session.add(repository)
            session.flush()
            self.repository_id = repository.id

    def tearDown(self) -> None:
        with get_session() as session:
            session.query(CodeChunk).filter(
                CodeChunk.repository_id == self.repository_id
            ).delete()
            repo = session.get(Repository, self.repository_id)
            if repo is not None:
                session.delete(repo)
        self._tmp.cleanup()

    def test_ingest_stores_embeddings(self) -> None:
        with get_session() as session:
            files, chunks = self.ingestion.ingest(session, self.repository_id)
        self.assertEqual(files, 2)
        with get_session() as session:
            stored = (
                session.query(CodeChunk)
                .filter(CodeChunk.repository_id == self.repository_id)
                .all()
            )
            self.assertEqual(chunks, len(stored))
            for chunk in stored:
                self.assertEqual(len(chunk.embedding), EMBEDDING_DIMENSIONS)

    def test_reingestion_replaces_chunks(self) -> None:
        with get_session() as session:
            first_files, first_chunks = self.ingestion.ingest(session, self.repository_id)
        with get_session() as session:
            second_files, second_chunks = self.ingestion.ingest(session, self.repository_id)
        self.assertEqual((first_files, first_chunks), (second_files, second_chunks))
        with get_session() as session:
            stored = (
                session.query(CodeChunk)
                .filter(CodeChunk.repository_id == self.repository_id)
                .count()
            )
        self.assertEqual(stored, second_chunks)

    def test_retrieval_ranks_related_chunk_first(self) -> None:
        with get_session() as session:
            self.ingestion.ingest(session, self.repository_id)

        retriever = Retriever(embedder=type("E", (Embedder,), {
            "embed_texts": lambda self, texts: [_fake_vector(t) for t in texts]
        })())
        with get_session() as session:
            results = retriever.retrieve(
                session=session,
                question="where is validateJwt token signature verification implemented?",
                repository_id=self.repository_id,
                top_k=1,
            )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].file_path, "src/jwt.ts")

    def test_repository_without_supported_files_marked_error(self) -> None:
        empty_dir = Path(self._tmp.name) / "empty-repo"
        empty_dir.mkdir()
        with get_session() as session:
            repository = Repository(name="empty", path=str(empty_dir), status="pending")
            session.add(repository)
            session.flush()
            empty_id = repository.id

        try:
            with get_session() as session:
                with self.assertRaises(ZeroSupportedFilesError):
                    self.ingestion.ingest(session, empty_id)
            with get_session() as session:
                self.assertEqual(session.get(Repository, empty_id).status, "error")
        finally:
            with get_session() as session:
                repo = session.get(Repository, empty_id)
                if repo is not None:
                    session.delete(repo)


if __name__ == "__main__":
    unittest.main()
