"""Repository management API routes (register, ingest, list)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.core.database import get_session
from app.core.logging import get_logger
from app.models import Repository
from app.schemas.chat import (
    ArchitectureResponse,
    IngestionResultResponse,
    RepositoryCreateRequest,
    RepositoryResponse,
)
from app.services.architecture_service import ArchitectureService
from app.services.ingestion_service import (
    IngestionService,
    RepositoryTooLargeError,
    ZeroSupportedFilesError,
)
from app.services.llm_provider import LLMProviderError

logger = get_logger(__name__)

router = APIRouter(prefix="/api/repositories", tags=["repositories"])


@router.post("", response_model=RepositoryResponse)
def create_repository(payload: RepositoryCreateRequest) -> RepositoryResponse:
    """Register a repository by local filesystem path."""
    from pathlib import Path

    if not Path(payload.path).is_dir():
        raise HTTPException(status_code=400, detail="Repository path does not exist")

    try:
        with get_session() as session:
            repository = Repository(name=payload.name, path=payload.path, status="pending")
            session.add(repository)
            session.flush()
            logger.info("Repository registered: %s (%s)", repository.name, repository.id)
            return RepositoryResponse(
                id=repository.id, name=repository.name, path=repository.path, status=repository.status
            )
    except LLMProviderError as exc:
        raise HTTPException(status_code=503, detail="AI provider is unavailable") from exc
    except Exception:
        logger.exception("Repository registration failed")
        raise HTTPException(status_code=500, detail="Internal server error") from None


@router.post("/{repository_id}/ingest", response_model=IngestionResultResponse)
def ingest_repository(repository_id: uuid.UUID) -> IngestionResultResponse:
    """Discover files, chunk code, generate embeddings and store them."""
    try:
        with get_session() as session:
            files_discovered, chunks_created = IngestionService().ingest(session, repository_id)
            repository = session.get(Repository, repository_id)
            status = repository.status if repository else "unknown"
        return IngestionResultResponse(
            repository_id=repository_id,
            status=status,
            files_discovered=files_discovered,
            chunks_created=chunks_created,
        )
    except ZeroSupportedFilesError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RepositoryTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMProviderError as exc:
        logger.error("Embedding generation failed: %s", exc)
        raise HTTPException(status_code=503, detail="AI provider is unavailable") from exc
    except Exception:
        logger.exception("Repository ingestion failed")
        raise HTTPException(status_code=500, detail="Internal server error") from None


@router.get("", response_model=list[RepositoryResponse])
def list_repositories() -> list[RepositoryResponse]:
    try:
        with get_session() as session:
            repositories = session.scalars(select(Repository).order_by(Repository.created_at)).all()
            return [
                RepositoryResponse(id=r.id, name=r.name, path=r.path, status=r.status)
                for r in repositories
            ]
    except Exception:
        logger.exception("Listing repositories failed")
        raise HTTPException(status_code=500, detail="Internal server error") from None


@router.get("/{repository_id}/architecture", response_model=ArchitectureResponse)
def get_repository_architecture(repository_id: uuid.UUID) -> ArchitectureResponse:
    """Deterministic architecture analysis (stack, entry points, routes...)."""
    try:
        with get_session() as session:
            repository = session.get(Repository, repository_id)
            if repository is None:
                raise HTTPException(status_code=404, detail="Repository not found")
            report = ArchitectureService().build_report(session, repository_id)
            return ArchitectureResponse(
                repository_id=repository.id, sections=report.to_dict()
            )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Architecture analysis failed")
        raise HTTPException(status_code=500, detail="Internal server error") from None


@router.get("/{repository_id}", response_model=RepositoryResponse)
def get_repository(repository_id: uuid.UUID) -> RepositoryResponse:
    try:
        with get_session() as session:
            repository = session.get(Repository, repository_id)
            if repository is None:
                raise HTTPException(status_code=404, detail="Repository not found")
            return RepositoryResponse(
                id=repository.id, name=repository.name, path=repository.path, status=repository.status
            )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Fetching repository failed")
        raise HTTPException(status_code=500, detail="Internal server error") from None
