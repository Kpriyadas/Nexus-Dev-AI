"""Line-based code chunking with overlapping windows.

Each chunk keeps its file path and line range so answers can cite
exact sources (file + lines). Also hosts the language/file-extension
registry used across ingestion and retrieval.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings

# Single source of truth: language -> supported file extensions.
LANGUAGE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "python": (".py", ".pyi"),
    "javascript": (".js", ".jsx", ".mjs", ".cjs"),
    "typescript": (".ts", ".tsx"),
    "java": (".java",),
    "kotlin": (".kt", ".kts"),
    "c": (".c", ".h"),
    "cpp": (".cpp", ".cc", ".cxx", ".hpp", ".hh"),
    "csharp": (".cs",),
    "go": (".go",),
    "rust": (".rs",),
    "dart": (".dart",),
    "php": (".php",),
    "ruby": (".rb",),
    "swift": (".swift",),
    "scala": (".scala", ".sc"),
    "shell": (".sh", ".bash", ".zsh"),
    "sql": (".sql",),
    "html": (".html", ".htm"),
    "css": (".css", ".scss", ".sass", ".less"),
    "json": (".json",),
    "yaml": (".yaml", ".yml"),
    "toml": (".toml",),
    "xml": (".xml",),
    "groovy": (".gradle", ".groovy"),
    "markdown": (".md",),
}

_EXTENSION_TO_LANGUAGE = {
    ext: lang for lang, exts in LANGUAGE_EXTENSIONS.items() for ext in exts
}


@dataclass(frozen=True)
class CodeChunk:
    content: str
    file_path: str
    start_line: int
    end_line: int
    language: str = ""


def chunk_text(
    content: str,
    file_path: str,
    language: str = "",
    chunk_size_lines: int | None = None,
    overlap_lines: int | None = None,
) -> list[CodeChunk]:
    """Split text into overlapping line windows.

    Chunk 1: lines 1..80, Chunk 2: lines 71..150, ... so code spanning
    a boundary remains partially represented in both chunks.
    """
    size = chunk_size_lines or settings.chunk_size_lines
    overlap = overlap_lines if overlap_lines is not None else settings.chunk_overlap_lines

    if size <= 0:
        raise ValueError("chunk_size_lines must be positive")
    if not 0 <= overlap < size:
        raise ValueError("overlap must be between 0 and chunk_size_lines - 1")

    lines = content.splitlines()
    if not lines:
        return []

    chunks: list[CodeChunk] = []
    step = size - overlap
    start = 0
    while start < len(lines):
        window = lines[start : start + size]
        chunks.append(
            CodeChunk(
                content="\n".join(window),
                file_path=file_path,
                start_line=start + 1,
                end_line=start + len(window),
                language=language,
            )
        )
        if start + size >= len(lines):
            break
        start += step
    return chunks


def extension_to_language(extension: str) -> str:
    return _EXTENSION_TO_LANGUAGE.get(extension.lower(), "")
