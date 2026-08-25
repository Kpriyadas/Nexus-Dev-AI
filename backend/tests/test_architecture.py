"""Tests for deterministic repository-architecture analysis.

Covers: tech stack / entry points / modules / API routes / services /
data storage / integrations / auth / config files across Kotlin, Java,
JavaScript/TypeScript, Python, Go, Rust and Dart; digest rendering;
RAG prompt integration; DB-backed report building and the HTTP endpoint.

Run from backend/: python -m tests.test_architecture
"""

from __future__ import annotations

import tempfile
import unittest
import unittest.mock
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine, get_session
from app.main import app
from app.models import CodeChunk, Repository
from app.rag.architecture import (
    ArchitectureReport,
    analyze_architecture,
)
from app.services.chat_service import build_rag_prompt
from app.services.retrieval_service import RetrievalService
from app.rag.retriever import RetrievedChunk


def mk(path: str, content: str) -> tuple[str, str]:
    return (path, content)


def labels(report: ArchitectureReport, section: str) -> list[str]:
    return [f.label for f in report.sections.get(section, [])]


class KotlinAndroidTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = analyze_architecture(
            [
                mk(
                    "app/src/main/java/com/lumiq/app/LumiqApp.kt",
                    "package com.lumiq.app\n\nclass LumiqApp : Application() {\n}\n",
                ),
                mk(
                    "app/src/main/java/com/lumiq/app/MainActivity.kt",
                    "class MainActivity : ComponentActivity() {\n}\n",
                ),
                mk(
                    "app/src/main/AndroidManifest.xml",
                    "<manifest>\n"
                    '  <application android:name=".LumiqApp">\n'
                    '    <activity android:name="com.lumiq.app.MainActivity" />\n'
                    "  </application>\n</manifest>\n",
                ),
                mk(
                    "app/build.gradle.kts",
                    "plugins { id(\"com.android.application\") }\n"
                    "dependencies { implementation(\"androidx.compose.ui:ui\") }\n",
                ),
                mk("gradle/libs.versions.toml", "[versions]\nkotlin = \"1.9.0\"\n"),
            ]
        )

    def test_stack_identifies_kotlin_gradle_and_compose(self) -> None:
        stack = " | ".join(labels(self.report, "tech_stack"))
        self.assertIn("Kotlin", stack)
        self.assertIn("Jetpack Compose", stack)

    def test_entry_points_include_application_and_activity(self) -> None:
        entries = labels(self.report, "entry_points")
        self.assertTrue(any("LumiqApp" in e and "Application()" in e for e in entries))
        self.assertTrue(any("MainActivity" in e for e in entries))
        self.assertTrue(any("declared activity" in e for e in entries))

    def test_manifest_activity_finding_has_source_ref(self) -> None:
        finding = next(
            f
            for f in self.report.sections["entry_points"]
            if "declared activity" in f.label
        )
        self.assertEqual(finding.source_path, "app/src/main/AndroidManifest.xml")
        self.assertEqual(finding.line, 3)

    def test_config_files_listed(self) -> None:
        configs = labels(self.report, "config_files")
        self.assertIn("build.gradle.kts", configs)
        self.assertIn("AndroidManifest.xml", configs)


class PythonFastApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = analyze_architecture(
            [
                mk(
                    "backend/app/main.py",
                    "from fastapi import FastAPI\n\n"
                    "app = FastAPI()\n\n"
                    '@app.get("/health")\n'
                    "def health():\n    return {\"ok\": True}\n",
                ),
                mk(
                    "backend/app/api/routes/users.py",
                    "from fastapi import APIRouter\n\n"
                    'router = APIRouter(prefix="/users")\n\n'
                    '@router.post("/")\n'
                    "def create_user():\n    ...\n",
                ),
                mk(
                    "backend/requirements.txt",
                    "fastapi==0.110.0\nsqlalchemy==2.0\npsycopg[binary]\n",
                ),
                mk(
                    "backend/app/services/auth_service.py",
                    "import jwt\n\n"
                    "class AuthService:\n"
                    "    def decode(self, token): ...\n",
                ),
                mk(
                    "backend/app/db.py",
                    "engine = create_engine(\"postgresql://localhost/nexus\")\n",
                ),
                mk(
                    "backend/app/integrations.py",
                    "SLACK_WEBHOOK = \"https://hooks.slack.com/services/T000/B000\"\n",
                ),
            ]
        )

    def test_stack_fastapi(self) -> None:
        self.assertIn("FastAPI", labels(self.report, "tech_stack"))

    def test_routes_with_methods_and_paths(self) -> None:
        apis = labels(self.report, "apis")
        self.assertTrue(any("GET /health" in a for a in apis))
        self.assertTrue(any("POST /" in a for a in apis))
        self.assertTrue(any("/users" in a for a in apis))

    def test_route_line_numbers_are_real(self) -> None:
        finding = next(f for f in self.report.sections["apis"] if "/health" in f.label)
        self.assertEqual(finding.source_path, "backend/app/main.py")
        self.assertEqual(finding.line, 5)

    def test_storage_and_auth_detected(self) -> None:
        self.assertIn("SQLAlchemy ORM", labels(self.report, "data_storage"))
        self.assertIn("PostgreSQL", " | ".join(labels(self.report, "data_storage")))
        self.assertTrue(any("JWT" in a for a in labels(self.report, "auth")))
        self.assertTrue(any(a.startswith("AuthService") or "AuthService" in a
                            for a in labels(self.report, "services")))

    def test_external_host_captured(self) -> None:
        hosts = labels(self.report, "integrations")
        self.assertTrue(any("hooks.slack.com" in h for h in hosts))


class TypeScriptReactTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = analyze_architecture(
            [
                mk(
                    "frontend/package.json",
                    '{"dependencies": {"react": "18.0.0", "axios": "1.6.0"}}',
                ),
                mk(
                    "frontend/src/main.tsx",
                    "import { createRoot } from 'react-dom/client';\n"
                    "createRoot(document.getElementById('root')).render(<App />);\n",
                ),
                mk(
                    "server/index.js",
                    "const express = require('express');\n"
                    "const app = express();\n"
                    "app.get('/api/items', handler);\n"
                    "app.post('/api/orders', handler);\n",
                ),
                mk(
                    "server/prisma/schema.prisma",
                    "model User { id Int @id }\n",
                ),
            ]
        )

    def test_react_and_express_stack(self) -> None:
        stack = " | ".join(labels(self.report, "tech_stack"))
        self.assertIn("React", stack)
        self.assertIn("Express", stack)

    def test_entry_point_and_routes(self) -> None:
        self.assertTrue(any("React DOM mount" in e for e in labels(self.report, "entry_points")))
        apis = " | ".join(labels(self.report, "apis"))
        self.assertIn("GET /api/items", apis)
        self.assertIn("POST /api/orders", apis)

    def test_prisma_and_axios(self) -> None:
        self.assertIn("Prisma ORM", labels(self.report, "data_storage"))
        self.assertIn("axios HTTP client", labels(self.report, "integrations"))


class GoTests(unittest.TestCase):
    def test_go_main_gin_gorm(self) -> None:
        report = analyze_architecture(
            [
                mk(
                    "cmd/server/main.go",
                    "package main\n\n"
                    "func main() {\n"
                    "\tr := gin.Default()\n"
                    '\tr.GET("/ping", pong)\n'
                    "\tr.POST(\"/items\", create)\n"
                    "}",
                ),
                mk("go.mod", "module example.com/api\n"),
                mk("internal/store/db.go", "db, err := gorm.Open(postgres.Open(dsn))\n"),
            ]
        )
        self.assertTrue(any(e == "func main()" for e in labels(report, "entry_points")))
        apis = " | ".join(labels(report, "apis"))
        self.assertIn("GET \"/ping\"", apis)
        self.assertIn("GORM", labels(report, "data_storage"))
        self.assertIn("Go modules", labels(report, "tech_stack"))


class RustTests(unittest.TestCase):
    def test_rust_actix(self) -> None:
        report = analyze_architecture(
            [
                mk(
                    "src/main.rs",
                    "#[get(\"/users/{id}\")]\nasync fn get_user() -> impl Responder { todo!() }\n\n"
                    "#[actix_web::main]\nasync fn main() -> std::io::Result<()> { HttpServer::new().run().await }",
                ),
                mk("Cargo.toml", "[dependencies]\nactix-web = \"4\"\ntokio = \"1\"\n"),
            ]
        )
        self.assertTrue(any("fn main" in e for e in labels(report, "entry_points")))
        self.assertTrue(any("get \"/users/{id}\"" in a.lower() for a in labels(report, "apis")))
        self.assertIn("Actix Web", labels(report, "tech_stack"))
        self.assertIn("Rust/Cargo", labels(report, "tech_stack"))


class DartFlutterTests(unittest.TestCase):
    def test_dart_flutter(self) -> None:
        report = analyze_architecture(
            [
                mk(
                    "lib/main.dart",
                    "void main() {\n  runApp(const NexusApp());\n}\n",
                ),
                mk(
                    "pubspec.yaml",
                    "name: nexus_mobile\ndependencies:\n  flutter:\n    sdk: flutter\n  dio: ^5.0.0\n",
                ),
                mk("lib/data/local/cache.dart", "final box = await Hive.openBox('cache');\n"),
            ]
        )
        self.assertTrue(any("Dart main" in e for e in labels(report, "entry_points")))
        self.assertIn("Flutter/Dart", labels(report, "tech_stack"))
        self.assertIn("Hive (Flutter)", labels(report, "data_storage"))
        modules = " | ".join(labels(report, "modules"))
        self.assertIn("data", modules)


class JavaSpringTests(unittest.TestCase):
    def test_spring_boot_service_security(self) -> None:
        report = analyze_architecture(
            [
                mk(
                    "src/main/java/com/acme/NexusApplication.java",
                    "@SpringBootApplication\npublic class NexusApplication {\n"
                    "  public static void main(String[] args) { SpringApplication.run(); }\n}",
                ),
                mk(
                    "src/main/java/com/acme/user/UserController.java",
                    "@RestController\npublic class UserController {\n"
                    '  @GetMapping("/api/users")\n  public List<User> list() { ... }\n}',
                ),
                mk(
                    "src/main/java/com/acme/order/OrderService.java",
                    "@Service\npublic class OrderService { }",
                ),
                mk(
                    "src/main/resources/application.yml",
                    "spring:\n  security:\n    oauth2:\n      client:\n        provider: oidc",
                ),
            ]
        )
        entries = " | ".join(labels(report, "entry_points"))
        self.assertIn("Spring Boot application class", entries)
        self.assertIn("public static void main", entries)
        apis = " | ".join(labels(report, "apis"))
        self.assertIn("@Get", apis)
        self.assertIn("/api/users", apis)
        services = " | ".join(labels(report, "services"))
        self.assertIn("OrderService", services)
        auth = " | ".join(labels(report, "auth"))
        self.assertIn("OAuth", auth)
        self.assertIn("Spring Security", auth)


class ModuleDetectionTests(unittest.TestCase):
    def test_modules_grouped_by_directory_after_stop_segments(self) -> None:
        files = [
            mk("app/src/main/java/com/lumiq/app/ui/theme/Theme.kt", "x"),
            mk("app/src/main/java/com/lumiq/app/ui/theme/Type.kt", "x"),
            mk("app/src/main/java/com/lumiq/app/ui/screens/Home.kt", "x"),
            mk("app/src/main/java/com/lumiq/app/di/AppModule.kt", "x"),
            mk("README.md", "docs"),
        ]
        report = analyze_architecture(files)
        module_text = " | ".join(labels(report, "modules"))
        self.assertIn("ui/theme", module_text)
        self.assertIn("ui/screens", module_text)
        self.assertIn("di", module_text)

    def test_empty_and_noise_input_is_safe(self) -> None:
        report = analyze_architecture([])
        for section in ("tech_stack", "entry_points", "apis"):
            self.assertEqual(report.sections.get(section), [])
        self.assertEqual(report.render_digest(), "")


class DigestAndPromptTests(unittest.TestCase):
    def _report(self) -> ArchitectureReport:
        return analyze_architecture(
            [
                mk(
                    "src/jwt.ts",
                    "export function validateJwt(token: string): boolean {\n  return verify(token);\n}\n",
                ),
                mk(
                    "package.json",
                    '{"dependencies": {"express": "4"}}',
                ),
            ]
        )

    def test_digest_contains_sections_and_refs(self) -> None:
        digest = self._report().render_digest()
        self.assertIn("Tech stack:", digest)
        self.assertIn("[", digest)  # source refs present

    def test_digest_respects_max_chars(self) -> None:
        digest = self._report().render_digest(max_chars=40)
        self.assertLessEqual(len(digest), 40)

    def test_deterministic_output(self) -> None:
        files = [
            mk("a.py", '@router.get("/x")\n'),
            mk("b.py", '@router.post("/y")\n'),
        ]
        self.assertEqual(
            analyze_architecture(files).to_dict(),
            analyze_architecture(list(reversed(files))).to_dict(),
        )

    def test_prompt_includes_architecture_section(self) -> None:
        chunk = RetrievedChunk(content="code", file_path="a.py", start_line=1, end_line=1, score=0.5)
        digest = self._report().render_digest()
        prompt = build_rag_prompt("Explain this project", [chunk], architecture_digest=digest)
        self.assertIn("REPOSITORY ARCHITECTURE SUMMARY", prompt)
        self.assertIn("Tech stack:", prompt)

    def test_prompt_without_digest_unchanged(self) -> None:
        chunk = RetrievedChunk(content="code", file_path="a.py", start_line=1, end_line=1, score=0.5)
        prompt = build_rag_prompt("question", [chunk])
        self.assertNotIn("ARCHITECTURE SUMMARY", prompt)


def _db_available() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@unittest.skipUnless(_db_available(), "PostgreSQL is not reachable")
class ArchitectureServiceDbTests(unittest.TestCase):
    """DB-backed report building + HTTP endpoint over real chunks."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        (root / "src").mkdir()
        (root / "src" / "auth_service.py").write_text("import jwt\n")

        self.client = TestClient(app)
        response = self.client.post(
            "/api/repositories",
            json={"name": "arch-test", "path": str(root)},
        )
        self.assertEqual(response.status_code, 200)
        self.repository_id = uuid.UUID(response.json()["id"])

        with get_session() as session:
            session.add(
                CodeChunk(
                    repository_id=self.repository_id,
                    file_path="src/auth_service.py",
                    content="import jwt\n\nclass AuthService:\n    pass\n",
                    start_line=1,
                    end_line=4,
                    language="python",
                    embedding=[0.0] * settings.embedding_dimensions,
                )
            )

    def tearDown(self) -> None:
        with get_session() as session:
            session.query(CodeChunk).filter(
                CodeChunk.repository_id == self.repository_id
            ).delete()
            repo = session.get(Repository, self.repository_id)
            if repo is not None:
                session.delete(repo)
        self._tmp.cleanup()

    def test_build_report_from_stored_chunks(self) -> None:
        from app.services.architecture_service import ArchitectureService

        with get_session() as session:
            report = ArchitectureService().build_report(session, self.repository_id)
        self.assertTrue(any("JWT" in a for a in labels(report, "auth")))
        self.assertTrue(any("AuthService" in s for s in labels(report, "services")))

    def test_architecture_endpoint_returns_sections(self) -> None:
        response = self.client.get(f"/api/repositories/{self.repository_id}/architecture")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["repository_id"], str(self.repository_id))
        joined = repr(body["sections"])
        self.assertIn("JWT tokens", joined)
        self.assertIn("AuthService", joined)

    def test_architecture_endpoint_unknown_repo_404(self) -> None:
        response = self.client.get(
            f"/api/repositories/{uuid.uuid5(uuid.NAMESPACE_DNS, 'missing')}/architecture"
        )
        self.assertEqual(response.status_code, 404)


class ReactNativeArchitectureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = analyze_architecture(
            [
                mk("package.json", '{"dependencies": {"react": "18.2.0", "react-native": "0.73.0"}}'),
                mk(
                    "index.android.js",
                    "import { AppRegistry } from 'react-native';\n"
                    "import App from './App';\n"
                    "AppRegistry.registerComponent('Nexus', () => App);\n",
                ),
                mk(
                    "index.ios.js",
                    "import { AppRegistry } from 'react-native';\n"
                    "import App from './App';\n"
                    "AppRegistry.registerComponent('Nexus', () => App);\n",
                ),
                mk(
                    "App.tsx",
                    "import React from 'react';\n"
                    "import { NavigationContainer } from '@react-navigation/native';\n"
                    "export default function App() {\n"
                    "  return <NavigationContainer><Root /></NavigationContainer>;\n"
                    "}\n",
                ),
            ]
        )

    def test_react_native_stack_detected(self) -> None:
        self.assertIn("React Native", labels(self.report, "tech_stack"))

    def test_appregistry_registration_entry_points(self) -> None:
        entries = labels(self.report, "entry_points")
        self.assertIn("Nexus registered via AppRegistry", entries)
        finding = next(
            f
            for f in self.report.sections["entry_points"]
            if f.label == "Nexus registered via AppRegistry"
        )
        self.assertEqual(finding.source_path, "index.android.js")
        self.assertEqual(finding.line, 3)

    def test_navigation_initialization_entry_point(self) -> None:
        finding = next(
            (
                f
                for f in self.report.sections["entry_points"]
                if f.label == "React Navigation initialization"
            ),
            None,
        )
        self.assertIsNotNone(finding)
        assert finding is not None  # for type checkers
        self.assertEqual(finding.source_path, "App.tsx")
        self.assertGreaterEqual(finding.line or 0, 2)

    def test_canonical_rn_entry_files_listed(self) -> None:
        entries = labels(self.report, "entry_points")
        for name in ("index.android.js", "index.ios.js", "App.tsx"):
            self.assertIn(f"React Native entry file {name}", entries)

    def test_non_react_native_repo_gets_no_rn_findings(self) -> None:
        report = analyze_architecture(
            [
                mk("package.json", '{"dependencies": {"express": "4.18.0"}}'),
                mk("index.js", "const app = require('express')();\napp.listen(3000);\n"),
            ]
        )
        entries = labels(report, "entry_points")
        self.assertNotIn("React Native entry file index.js", entries)
        self.assertNotIn("React Native", labels(report, "tech_stack"))


if __name__ == "__main__":
    unittest.main()
