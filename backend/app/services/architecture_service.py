"""Architecture service: builds a deterministic ArchitectureReport for a
repository from its stored code chunks (no LLM, no filesystem access).

The report feeds repository-level questions ("Explain this project",
"What tech stack is used?", "How does the application start?") through the
normal chat/RAG flow as extra prompt context with source references.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CodeChunk
from app.rag.architecture import ArchitectureReport, analyze_architecture


def load_repository_files(session: Session, repository_id: uuid.UUID) -> list[tuple[str, str]]:
    """Load all stored chunks for a repository grouped per file as
    (file_path, joined_content) pairs, ordered deterministically by path."""
    rows = session.execute(
        select(CodeChunk.file_path, CodeChunk.content, CodeChunk.start_line)
        .where(CodeChunk.repository_id == repository_id)
        .order_by(CodeChunk.file_path, CodeChunk.start_line)
    ).all()

    contents: dict[str, list[str]] = {}
    order: list[str] = []
    for file_path, content, _start in rows:
        if file_path not in contents:
            contents[file_path] = []
            order.append(file_path)
        # Chunk windows may overlap; join with newlines so line offsets
        # stay approximately correct for source-reference rendering.
        contents[file_path].append(content)

    return [(path, "\n".join(contents[path])) for path in order]


class ArchitectureService:
    def build_report(self, session: Session, repository_id: uuid.UUID) -> ArchitectureReport:
        """Load all stored chunks grouped per file and analyze them."""
        return analyze_architecture(load_repository_files(session, repository_id))
