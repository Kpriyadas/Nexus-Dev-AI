"""Chat API route.

The route never calls the LLM directly; it delegates to ChatService.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.core.database import get_session
from app.core.logging import get_logger
from app.models import Repository
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_service import ChatService
from app.services.llm_provider import LLMProviderError

logger = get_logger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


def _resolve_repository_id(session, requested: uuid.UUID | None) -> uuid.UUID:
    if requested is not None:
        return requested

    repositories = session.scalars(select(Repository)).all()
    if len(repositories) == 1:
        return repositories[0].id
    raise LookupError(
        "No repository specified. Pass repository_id or ingest exactly one repository first."
    )


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    """Answer a question about an ingested repository (RAG)."""
    try:
        with get_session() as session:
            repository_id = _resolve_repository_id(session, payload.repository_id)
            return ChatService().ask(session, payload.message, repository_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMProviderError as exc:
        logger.error("LLM request failed: %s", exc)
        raise HTTPException(status_code=503, detail="AI provider is unavailable") from exc
    except Exception:
        logger.exception("Chat request failed")
        raise HTTPException(status_code=500, detail="Internal server error") from None
