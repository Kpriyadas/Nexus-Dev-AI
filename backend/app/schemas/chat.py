"""Request/response contracts for the chat and repository APIs."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    repository_id: uuid.UUID | None = None


class SourceReference(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    score: float | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceReference] = []


class RepositoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    path: str = Field(min_length=1, max_length=1024)


class RepositoryResponse(BaseModel):
    id: uuid.UUID
    name: str
    path: str
    status: str


class IngestionResultResponse(BaseModel):
    repository_id: uuid.UUID
    status: str
    files_discovered: int
    chunks_created: int


class ArchitectureFindingOut(BaseModel):
    label: str
    detail: str = ""
    source_path: str
    line: int | None = None


class ArchitectureResponse(BaseModel):
    repository_id: uuid.UUID
    sections: dict[str, list[ArchitectureFindingOut]] = {}
