"""Retrieval service: question embedding + top-K semantic search."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.rag.retriever import Retriever, RetrievedChunk


class RetrievalService:
    def __init__(self, retriever: Retriever | None = None) -> None:
        self._retriever = retriever or Retriever()

    def retrieve_relevant_chunks(
        self,
        session: Session,
        question: str,
        repository_id: uuid.UUID,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        return self._retriever.retrieve(
            session=session,
            question=question,
            repository_id=repository_id,
            top_k=top_k or settings.retrieval_top_k,
        )
