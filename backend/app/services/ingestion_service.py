"""Ingestion service: discovery -> filtering -> reading -> chunking ->
embedding -> pgvector storage.

Security: repository contents are treated as untrusted input. Files are
only read as text; nothing is ever executed.
"""

from __future__ import annotations

import fnmatch
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.models import CodeChunk, Repository
from app.rag.chunker import LANGUAGE_EXTENSIONS, chunk_text, extension_to_language
from app.services.embedding_service import EmbeddingService

logger = get_logger(__name__)

# Derived from the single language registry in chunker.py.
SUPPORTED_EXTENSIONS = frozenset(
    ext for exts in LANGUAGE_EXTENSIONS.values() for ext in exts
)

IGNORED_DIRECTORIES = {
    ".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build",
    # build systems / IDE / tool caches (generated content)
    ".gradle", ".idea", ".vscode", ".pytest_cache", ".mypy_cache",
    ".dart_tool", ".next", ".nuxt", ".terraform", ".cache", "coverage",
    "target", "obj", "vendor", "Pods", "DerivedData", "__snapshots__",
}

# Generated / lock / minified files: noise for embeddings even though
# their extensions are supported.
GENERATED_FILE_PATTERNS = (
    "*.min.js", "*.min.css", "*.map", "*.lock",
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "*.pb.go", "*_pb2.py", "*.g.dart", "*.generated.*", "*.designer.cs",
)

MAX_FILE_SIZE_BYTES = 1_000_000  # 1 MB per-file safety limit
BINARY_SNIFF_BYTES = 8192


class ZeroSupportedFilesError(ValueError):
    """Raised when a repository contains no ingestable source files."""


class RepositoryTooLargeError(ValueError):
    """Raised when a repository exceeds the configured file-count cap."""


def _is_generated(path: Path) -> bool:
    name = path.name.lower()
    return any(fnmatch.fnmatch(name, pattern) for pattern in GENERATED_FILE_PATTERNS)


def _looks_binary(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return b"\x00" in handle.read(BINARY_SNIFF_BYTES)
    except OSError:
        return True


def discover_files(project_path: str, max_files: int | None = None) -> list[Path]:
    """Recursively scan a project for supported source files.

    Filters by file type, directory exclusions, existence, readability,
    binary content and generated/lockfile patterns. Security: files are
    only inspected as data; nothing is ever executed.
    """
    root = Path(project_path)
    if not root.is_dir():
        raise FileNotFoundError(f"Project path is not a directory: {project_path}")

    discovered: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRECTORIES for part in path.parts):
            continue
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        if _is_generated(path):
            logger.info("Skipping generated/lockfile: %s", path.name)
            continue
        try:
            if path.stat().st_size > MAX_FILE_SIZE_BYTES:
                logger.info("Skipping oversized file: %s", path.name)
                continue
        except OSError:
            continue
        if _looks_binary(path):
            logger.info("Skipping binary-content file: %s", path.name)
            continue
        discovered.append(path)
        if max_files is not None and len(discovered) > max_files:
            raise RepositoryTooLargeError(
                f"Repository exceeds the maximum of {max_files} supported files"
            )

    logger.info("File discovery found %d supported files", len(discovered))
    return sorted(discovered)


def read_file(path: Path) -> str | None:
    """Read a source file as normalized UTF-8 text; skip undecodable files."""
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        logger.info("Skipping unreadable file %s (%s)", path.name, exc.__class__.__name__)
        return None


class IngestionService:
    def __init__(self, embedding_service: EmbeddingService | None = None) -> None:
        self._embedding_service = embedding_service or EmbeddingService()

    def ingest(self, session: Session, repository_id: uuid.UUID) -> tuple[int, int]:
        """Run the full pipeline for an existing repository row.

        Returns (files_discovered, chunks_created).
        """
        repository = session.get(Repository, repository_id)
        if repository is None:
            raise ValueError(f"Repository {repository_id} not found")

        logger.info("Repository ingestion started: %s", repository.name)
        repository.status = "in_progress"

        try:
            files = discover_files(repository.path, max_files=settings.repo_max_files)
            if not files:
                raise ZeroSupportedFilesError(
                    f"Repository '{repository.name}' contains no supported source files "
                    f"({len(SUPPORTED_EXTENSIONS)} extensions registered)"
                )
            all_chunks: list[tuple[str, str, int, int]] = []  # (content, file_path, start, end)

            for path in files:
                content = read_file(path)
                if not content or not content.strip():
                    continue
                relative_path = str(path.relative_to(Path(repository.path))).replace("\\", "/")
                language = extension_to_language(path.suffix.lower())
                for chunk in chunk_text(content, relative_path, language):
                    # Truncate pathological lines so embeddings stay within limits.
                    safe_content = "\n".join(line[:2000] for line in chunk.content.splitlines())
                    all_chunks.append(
                        (safe_content, chunk.file_path, chunk.start_line, chunk.end_line)
                    )

            # Re-ingestion replaces previous embeddings for this repository.
            session.query(CodeChunk).filter(CodeChunk.repository_id == repository_id).delete()

            vectors = self._embedding_service.embed_chunks([c[0] for c in all_chunks])
            for (content, file_path, start_line, end_line), vector in zip(all_chunks, vectors):
                session.add(
                    CodeChunk(
                        repository_id=repository_id,
                        file_path=file_path,
                        content=content,
                        start_line=start_line,
                        end_line=end_line,
                        embedding=vector,
                    )
                )
        except Exception:
            # Persist the failure state even though the surrounding
            # session context will roll back the ingestion changes.
            repository.status = "error"
            session.commit()
            raise

        repository.status = "ready"
        logger.info(
            "Repository ingestion completed: %d files, %d chunks", len(files), len(all_chunks)
        )
        return len(files), len(all_chunks)
