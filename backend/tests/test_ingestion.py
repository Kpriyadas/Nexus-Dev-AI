"""Ingestion unit tests: file discovery, filtering and chunking.

Run from backend/: python -m tests.test_ingestion
"""

from __future__ import annotations

from pathlib import Path

from app.rag.chunker import (
    LANGUAGE_EXTENSIONS,
    chunk_text,
    extension_to_language,
)
from app.services.ingestion_service import (
    IGNORED_DIRECTORIES,
    RepositoryTooLargeError,
    SUPPORTED_EXTENSIONS,
    discover_files,
)

import tempfile
import unittest


def make_project(root: Path) -> None:
    (root / "src" / "auth").mkdir(parents=True)
    (root / "src" / "services").mkdir(parents=True)
    (root / "node_modules" / "lib").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "venv").mkdir()

    (root / "src" / "auth" / "authService.ts").write_text("export const login = () => {};\n")
    (root / "src" / "services" / "api.py").write_text("def call_login_api():\n    pass\n")
    (root / "README.md").write_text("# Demo\n")
    (root / "config.yaml").write_text("debug: true\n")
    (root / "image.png").write_bytes(b"\x89PNG\r\n")  # unsupported type
    (root / "node_modules" / "lib" / "index.js").write_text("// dependency noise\n")
    (root / ".git" / "config").write_text("[core]\n")
    (root / "venv" / "pyvenv.cfg").write_text("home = python\n")


# One representative file per registered language.
LANGUAGE_SAMPLE_FILES = {
    "python": "main.py",
    "javascript": "app.js",
    "typescript": "index.tsx",
    "java": "Main.java",
    "kotlin": "MainActivity.kt",
    "csharp": "Program.cs",
    "cpp": "engine.cpp",
    "c": "util.c",
    "go": "server.go",
    "rust": "lib.rs",
    "dart": "widget.dart",
    "php": "router.php",
    "ruby": "app.rb",
    "swift": "View.swift",
    "scala": "Service.scala",
    "shell": "deploy.sh",
    "sql": "schema.sql",
    "html": "page.html",
    "css": "theme.scss",
    "json": "manifest.json",
    "yaml": "pipeline.yml",
    "toml": "pyproject.toml",
    "xml": "AndroidManifest.xml",
    "groovy": "build.gradle",
    "markdown": "GUIDE.md",
}


class LanguageRegistryTests(unittest.TestCase):
    REQUIRED_LANGUAGES = {
        "python", "java", "javascript", "typescript", "kotlin", "c", "cpp",
        "csharp", "go", "rust", "dart", "php", "ruby", "swift", "scala",
        "shell", "sql", "html", "css", "json", "yaml", "toml", "xml",
        "groovy", "markdown",
    }

    def test_registry_covers_all_required_languages(self) -> None:
        self.assertTrue(self.REQUIRED_LANGUAGES.issubset(LANGUAGE_EXTENSIONS))

    def test_every_registered_extension_maps_back_to_language(self) -> None:
        for language, extensions in LANGUAGE_EXTENSIONS.items():
            for ext in extensions:
                self.assertEqual(extension_to_language(ext), language)

    def test_unknown_extension_has_no_language(self) -> None:
        self.assertEqual(extension_to_language(".xyz"), "")


class FileDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "demo-project"
        make_project(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_discovers_supported_files_only(self) -> None:
        files = discover_files(str(self.root))
        relative_names = {f.relative_to(self.root).as_posix() for f in files}
        self.assertEqual(
            relative_names,
            {
                "src/auth/authService.ts",
                "src/services/api.py",
                "README.md",
                "config.yaml",
            },
        )

    def test_ignores_dependency_directories(self) -> None:
        files = discover_files(str(self.root))
        for f in files:
            for part in f.parts:
                self.assertNotIn(part, IGNORED_DIRECTORIES)

    def test_supported_extensions_derived_from_language_registry(self) -> None:
        expected = {ext for exts in LANGUAGE_EXTENSIONS.values() for ext in exts}
        self.assertEqual(set(SUPPORTED_EXTENSIONS), expected)


class MultiLanguageDiscoveryTests(unittest.TestCase):
    """One representative file per language must be discovered."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "polyglot"
        for name in LANGUAGE_SAMPLE_FILES.values():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(f"// sample {name}\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_representative_file_per_language_discovered(self) -> None:
        files = discover_files(str(self.root))
        found = {f.name for f in files}
        self.assertEqual(found, set(LANGUAGE_SAMPLE_FILES.values()))
        self.assertEqual(len(files), len(LANGUAGE_SAMPLE_FILES))

    def test_each_discovered_file_gets_correct_language(self) -> None:
        for path in discover_files(str(self.root)):
            expected = next(
                lang
                for lang, exts in LANGUAGE_EXTENSIONS.items()
                if path.suffix.lower() in exts
            )
            self.assertEqual(extension_to_language(path.suffix), expected)


class ExclusionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "exclusions"
        self.root.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_generated_and_lockfiles_excluded(self) -> None:
        for name in (
            "app.min.js",
            "style.min.css",
            "bundle.js.map",
            "package-lock.json",
            "yarn.lock",
            "poetry.lock",
            "user.pb.go",
            "user_pb2.py",
            "home.g.dart",
            "Web.Designer.cs",
        ):
            (self.root / name).write_text("noise\n")
        (self.root / "real.js").write_text("export {};\n")
        files = discover_files(str(self.root))
        self.assertEqual([f.name for f in files], ["real.js"])

    def test_binary_content_skipped_even_with_supported_extension(self) -> None:
        (self.root / "fake.kt").write_bytes(b"class A {\x00\x01\x02}")
        (self.root / "real.kt").write_text("class B\n")
        files = discover_files(str(self.root))
        self.assertEqual([f.name for f in files], ["real.kt"])

    def test_oversized_file_skipped(self) -> None:
        big = self.root / "huge.json"
        with big.open("w") as handle:
            handle.write("x" * 1_100_000)
        (self.root / "ok.toml").write_text("a = 1\n")
        files = discover_files(str(self.root))
        self.assertEqual([f.name for f in files], ["ok.toml"])

    def test_repository_file_cap_raises(self) -> None:
        for i in range(3):
            (self.root / f"f{i}.md").write_text("x\n")
        with self.assertRaises(RepositoryTooLargeError):
            discover_files(str(self.root), max_files=2)

    def test_missing_path_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            discover_files(str(self.root / "does-not-exist"))


class ChunkingTests(unittest.TestCase):
    def test_small_file_single_chunk(self) -> None:
        chunks = chunk_text("a\nb\nc", file_path="x.py")
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].start_line, 1)
        self.assertEqual(chunks[0].end_line, 3)

    def test_overlapping_windows(self) -> None:
        lines = "\n".join(f"line{i}" for i in range(1, 201))  # 200 lines
        chunks = chunk_text(lines, file_path="big.ts", chunk_size_lines=80, overlap_lines=10)
        # Windows: 1-80, 71-150, 141-200
        self.assertEqual(len(chunks), 3)
        self.assertEqual((chunks[0].start_line, chunks[0].end_line), (1, 80))
        self.assertEqual((chunks[1].start_line, chunks[1].end_line), (71, 150))
        self.assertEqual((chunks[2].start_line, chunks[2].end_line), (141, 200))

    def test_chunks_keep_metadata(self) -> None:
        content = "\n".join("x" * 10 for _ in range(100))
        chunk = chunk_text(content, file_path="src/services/authService.ts", language="typescript")[0]
        self.assertEqual(chunk.file_path, "src/services/authService.ts")
        self.assertEqual(chunk.language, "typescript")

    def test_empty_content_no_chunks(self) -> None:
        self.assertEqual(chunk_text("", file_path="empty.py"), [])

    def test_invalid_overlap_raises(self) -> None:
        with self.assertRaises(ValueError):
            chunk_text("a\nb\nc", file_path="x.py", chunk_size_lines=5, overlap_lines=5)

    def test_extension_language_mapping(self) -> None:
        self.assertEqual(extension_to_language(".ts"), "typescript")
        self.assertEqual(extension_to_language(".py"), "python")
        self.assertEqual(extension_to_language(".xyz"), "")


if __name__ == "__main__":
    unittest.main()
