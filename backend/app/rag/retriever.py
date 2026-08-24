"""Semantic similarity search over stored code chunks using pgvector."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CodeChunk
from app.rag.embedder import Embedder


@dataclass(frozen=True)
class RetrievedChunk:
    content: str
    file_path: str
    start_line: int
    end_line: int
    score: float


class Retriever:
    def __init__(self, embedder: Embedder | None = None) -> None:
        self._embedder = embedder or Embedder()

    def retrieve(self, session: Session, question: str, repository_id: uuid.UUID, top_k: int) -> list[RetrievedChunk]:
        """Embed the question and find the top-K most similar chunks."""
        query_vector = self._embedder.embed_texts([question])[0]

        rows = session.execute(
            select(
                CodeChunk.content,
                CodeChunk.file_path,
                CodeChunk.start_line,
                CodeChunk.end_line,
                CodeChunk.embedding.cosine_distance(query_vector).label("distance"),
            )
            .where(CodeChunk.repository_id == repository_id)
            .order_by("distance")
            .limit(top_k)
        ).all()

        results = [
            RetrievedChunk(
                content=row.content,
                file_path=row.file_path,
                start_line=row.start_line,
                end_line=row.end_line,
                score=round(1.0 - row.distance, 4),
            )
            for row in rows
        ]
        return [r for r in results if r.score > 0]
