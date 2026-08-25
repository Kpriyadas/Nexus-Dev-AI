"""Tests for deterministic Data/API flow tracing.

Covers the layered flow graph (ui -> route -> controller -> service ->
repository -> storage) across Python/FastAPI, TypeScript/React + Express,
Kotlin/Android (Retrofit), Go, Rust and Dart; import/call/HTTP edge
extraction; ambiguity guards; rendering caps and determinism; plus
DB-backed graph building and an end-to-end HTTP chat test asserting the
flow summary reaches the RAG prompt.

Run from backend/: python -m tests.test_flow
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
from app.rag.embedder import Embedder
from app.rag.flow import build_flow_graph
from app.services.flow_service import FlowService
from app.services.llm_service import get_llm_service


def mk(path: str, content: str) -> tuple[str, str]:
    return (path, content)


class PythonFastApiFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_flow_graph(
            [
                mk(
                    "backend/app/main.py",
                    "from fastapi import FastAPI\n"
                    "from app.services.user_service import UserService\n\n"
                    "app = FastAPI()\n"
                    "@app.get(\"/users\")\n"
                    "def list_users():\n    return UserService().list_users()\n",
                ),
                mk(
                    "backend/app/services/user_service.py",
                    "from app.db.user_repository import UserRepository\n\n"
                    "class UserService:\n"
                    "    def list_users(self):\n        return UserRepository().all()\n",
                ),
                mk(
                    "backend/app/db/user_repository.py",
                    "class UserRepository:\n"
                    "    def all(self):\n"
                    "        return session.execute(select(User)).scalars()\n",
                ),
            ]
        )

    def test_stage_classification(self) -> None:
        stages = {n.path: n.stages for n in self.graph.nodes}
        self.assertIn("route", stages["backend/app/main.py"])
        self.assertIn("service", stages["backend/app/services/user_service.py"])
        self.assertIn("repository", stages["backend/app/db/user_repository.py"])
        self.assertIn("storage", stages["backend/app/db/user_repository.py"])

    def test_call_chain_route_service_repository(self) -> None:
        top = self.graph.chains[0]
        paths = [step.path for step in top.steps]
        self.assertEqual(paths[0], "backend/app/main.py")
        self.assertIn("backend/app/services/user_service.py", paths)
        self.assertIn("backend/app/db/user_repository.py", paths)

    def test_render_summary_has_refs_and_arrow(self) -> None:
        summary = self.graph.render_summary()
        self.assertIn("->", summary)
        self.assertIn("[backend/app/main.py:", summary)
        self.assertIn("relationship(s)", summary)


class TypeScriptExpressFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_flow_graph(
            [
                mk(
                    "frontend/src/ui/LoginScreen.tsx",
                    "export function LoginScreen() {\n"
                    "  const submit = () => {\n"
                    "    fetch('/api/login', { method: 'POST' });\n"
                    "  };\n"
                    "  return <form onSubmit={submit} />;\n}\n",
                ),
                mk(
                    "server/routes/auth.js",
                    "const authService = require('../services/authService');\n"
                    "router.post('/api/login', loginHandler);\n",
                ),
                mk(
                    "server/services/authService.js",
                    "const { prisma } = require('../db/prisma');\n"
                    "async function verifyCredentials(email) {\n"
                    "  return prisma.user.findFirst({ where: { email } });\n}",
                ),
                mk(
                    "server/db/prisma.js",
                    "const client = new PrismaClient();\nmodule.exports.prisma = client;\n",
                ),
            ]
        )

    def test_http_edge_links_ui_to_route(self) -> None:
        http_edges = [e for e in self.graph.edges if e.kind == "http"]
        self.assertTrue(http_edges)
        pair = {(e.source.path, e.target.path) for e in http_edges}
        self.assertIn(("frontend/src/ui/LoginScreen.tsx", "server/routes/auth.js"), pair)

    def test_import_edge_routes_to_service(self) -> None:
        imports = [
            (e.source.path, e.target.path)
            for e in self.graph.edges
            if e.kind == "import"
        ]
        self.assertIn(("server/routes/auth.js", "server/services/authService.js"), imports)

    def test_full_ui_to_storage_chain(self) -> None:
        chains = self.graph.chains
        self.assertTrue(chains)
        best_paths = [s.path for s in chains[0].steps]
        self.assertEqual(best_paths[0], "frontend/src/ui/LoginScreen.tsx")
        self.assertEqual(best_paths[-1], "server/db/prisma.js")

    def test_storage_classified_via_prisma(self) -> None:
        node = next(n for n in self.graph.nodes if n.path == "server/db/prisma.js")
        self.assertIn("storage", node.stages)


class KotlinAndroidRetrofitFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_flow_graph(
            [
                mk(
                    "app/src/main/java/com/app/ui/LoginScreen.kt",
                    "@Composable\nfun LoginScreen(viewModel: LoginViewModel) {\n"
                    "  Button(onClick = { viewModel.login() }) {}\n}\n",
                ),
                mk(
                    "app/src/main/java/com/app/ui/LoginViewModel.kt",
                    "class LoginViewModel(private val repo: AuthRepository) {\n"
                    "  fun login() { repo.signIn(user) }\n}\n",
                ),
                mk(
                    "app/src/main/java/com/app/data/AuthRepository.kt",
                    "class AuthRepositoryImpl(private val api: ApiService) : AuthRepository {\n"
                    "  override suspend fun signIn(u: User) { api.login(u) }\n}\n",
                ),
                mk(
                    "app/src/main/java/com/app/data/ApiService.kt",
                    "interface ApiService {\n"
                    '  @POST("auth/login")\n  suspend fun login(@Body body: LoginRequest)\n'
                    "}\n",
                ),
            ]
        )

    def test_ui_viewmodel_and_api_nodes(self) -> None:
        by_path = {n.path.rsplit("/", 1)[-1]: n for n in self.graph.nodes}
        self.assertIn("ui", by_path["LoginScreen.kt"].stages)
        self.assertIn(
            "service",
            by_path["LoginViewModel.kt"].stages,
            "ViewModels count as the service stage on Android",
        )
        api_node = next(n for n in self.graph.nodes if n.path.endswith("ApiService.kt"))
        self.assertIn("route", api_node.stages, "retrofit interface is an API declaration")

    def test_call_edge_scren_to_viewmodel(self) -> None:
        edges = {
            (e.source.path.rsplit("/", 1)[-1], e.target.path.rsplit("/", 1)[-1])
            for e in self.graph.edges
        }
        self.assertIn(("LoginScreen.kt", "LoginViewModel.kt"), edges)


class GoAndRustAndDartFlowTests(unittest.TestCase):
    def test_go_router_handler_store(self) -> None:
        graph = build_flow_graph(
            [
                mk(
                    "cmd/api/router.go",
                    "package api\n"
                    "func NewRouter(svc *service.UserService) *gin.Engine {\n"
                    '\tr.POST("/users", svc.CreateUser)\n'
                    "\tr.GET(\"/users/:id\", svc.GetUser)\n"
                    "\treturn r\n}",
                ),
                mk(
                    "internal/service/user.go",
                    "package service\n"
                    "func (s *UserService) CreateUser(c *gin.Context) {\n"
                    "\ts.store.InsertUser(c)\n}",
                ),
                mk(
                    "internal/store/users.go",
                    "package store\n"
                    "func (s *UserStore) InsertUser(c *gin.Context) {\n"
                    "\tdb.Exec(\"INSERT INTO users ...\")\n}",
                ),
            ]
        )
        summary = graph.render_summary()
        self.assertTrue(graph.edges)
        self.assertIn("[", summary)
        route_node = next(n for n in graph.nodes if n.path.endswith("router.go"))
        self.assertIn("route", route_node.stages)
        store_node = next(n for n in graph.nodes if n.path.endswith("users.go"))
        self.assertIn("repository", store_node.stages)

    def test_rust_actix_flow(self) -> None:
        graph = build_flow_graph(
            [
                mk(
                    "src/main.rs",
                    "#[actix_web::main]\nasync fn main() {\n"
                    "  HttpServer::new(|| App::new().service(create_user))\n}",
                ),
                mk(
                    "src/handlers/users.rs",
                    "#[post(\"/users\")]\npub async fn create_user(pool: DbPool) {\n"
                    "  repository::insert_user(&pool).await;\n}",
                ),
                mk(
                    "src/repository/mod.rs",
                    "pub async fn insert_user(pool: &DbPool) {\n"
                    "  diesel::insert_into(users::table).execute(conn);\n}",
                ),
            ]
        )
        handler = next(n for n in graph.nodes if n.path.endswith("users.rs"))
        self.assertIn("route", handler.stages)
        repo = next(n for n in graph.nodes if n.path.endswith("mod.rs"))
        self.assertIn("storage", repo.stages)
        self.assertTrue(any(e.kind == "call" for e in graph.edges))

    def test_dart_flutter_dio(self) -> None:
        graph = build_flow_graph(
            [
                mk(
                    "lib/ui/login_page.dart",
                    "class LoginPage extends StatelessWidget {\n"
                    "  void submit() => authService.login(email, password);\n}",
                ),
                mk(
                    "lib/services/auth.dart",
                    "import 'package:dio/dio.dart';\n"
                    "class AuthService {\n  Future<void> login(e, p) async {\n"
                    "    await dio.post('/auth/login');\n  }\n}",
                ),
                mk("lib/data/local/cache.dart",
                    "final box = await Hive.openBox('session');"),
            ]
        )
        ui = next(n for n in graph.nodes if n.path.endswith("login_page.dart"))
        self.assertIn("ui", ui.stages)
        service = next(n for n in graph.nodes if n.path.endswith("auth.dart"))
        self.assertIn("service", service.stages)
        cache = next(n for n in graph.nodes if n.path.endswith("cache.dart"))
        self.assertIn("storage", cache.stages)
        pairs = [(e.source.path, e.target.path) for e in graph.edges]
        self.assertIn(("lib/ui/login_page.dart", "lib/services/auth.dart"), pairs)


class EdgeGuardTests(unittest.TestCase):
    def test_ambiguous_names_create_no_edges(self) -> None:
        graph = build_flow_graph(
            [
                mk("a/service_a.py", "def process():\n    return helper()\n"),
                mk("b/service_b.py", "def process():\n    return 1\n"),
                mk("c/caller.py", "process()\n"),
            ]
        )
        call_targets = [
            e.target.path for e in graph.edges if e.kind == "call" and e.source.name == "process"
        ]
        self.assertEqual(call_targets, [])

    def test_builtins_never_create_edges(self) -> None:
        graph = build_flow_graph([mk("a/x.py", "print(len(items))\nsorted(data)\n")])
        self.assertFalse([e for e in graph.edges if e.kind == "call"])

    def test_self_edges_excluded(self) -> None:
        graph = build_flow_graph(
            [mk("a/solo.py", "class Handler:\n    def run(self):\n        self.process()\n"
                          "    def process(self): ...\n")]
        )
        for edge in graph.edges:
            self.assertNotEqual(edge.source.path, edge.target.path)


class RenderTests(unittest.TestCase):
    def test_empty_graph_renders_nothing(self) -> None:
        graph = build_flow_graph([mk("README.md", "docs only")])
        self.assertEqual(graph.render_summary(), "")
        self.assertEqual(graph.edges, [])
        self.assertEqual(graph.chains, [])

    def test_max_chars_respected(self) -> None:
        files = [
            mk(f"pkg{i}/service_x{i}.py", f"class ServiceX{i}:\n    def run{i}(self):\n        return RepoX{i}().save{i}()")
            for i in range(8)
        ]
        files += [
            mk(f"pkg{i}/repo_x{i}.py", f"class RepoX{i}:\n    def save{i}(self):\n        session.execute('select 1')")
            for i in range(8)
        ]
        graph = build_flow_graph(files)
        summary = graph.render_summary(max_chars=400)
        self.assertLessEqual(len(summary), 440)
        self.assertTrue(summary.strip())

    def test_deterministic_output(self) -> None:
        files = [
            mk("b/routes.py", "from a.svc import do_thing\n@router.post(\"/go\")\ndef go():\n    return do_thing()"),
            mk("a/svc.py", "from c.db import save\n@router.get(\"/g\")\ndef do_thing():\n    return save()"),
            mk("c/db.py", "def save():\n    return session.execute('select 1')"),
        ]
        forward = build_flow_graph(files).render_summary()
        backward = build_flow_graph(list(reversed(files))).render_summary()
        self.assertEqual(forward, backward)
        self.assertNotEqual(forward, "")


class ReactNativeStartupFlowTests(unittest.TestCase):
    FILES = [
        mk(
            "index.js",
            "import { AppRegistry } from 'react-native';\n"
            "import App from './App';\n"
            "AppRegistry.registerComponent('Nexus', () => App);\n",
        ),
        mk(
            "App.tsx",
            "import RootNavigator from './src/navigation/RootNavigator';\n"
            "export default function App() {\n"
            "  return <RootNavigator />;\n"
            "}\n",
        ),
        mk(
            "src/navigation/RootNavigator.tsx",
            "import { NavigationContainer } from '@react-navigation/native';\n"
            "import LoginScreen from '../screens/LoginScreen';\n"
            "export default function RootNavigator() {\n"
            "  return <NavigationContainer><LoginScreen /></NavigationContainer>;\n"
            "}\n",
        ),
        mk(
            "src/screens/LoginScreen.tsx",
            "import { View, Text } from 'react-native';\n"
            "export default function LoginScreen() {\n"
            "  return <View><Text>Login</Text></View>;\n"
            "}\n",
        ),
    ]

    def test_startup_chain_from_index_to_screen(self) -> None:
        graph = build_flow_graph(self.FILES)
        self.assertTrue(graph.chains)
        top = graph.chains[0].steps
        self.assertEqual(top[0].path, "index.js")
        self.assertEqual([step.name for step in top], [
            "index.js", "App", "RootNavigator", "LoginScreen",
        ])
        for step in top:
            self.assertGreaterEqual(step.line, 1)

    def test_startup_summary_rendered_with_refs(self) -> None:
        summary = build_flow_graph(self.FILES).render_summary()
        self.assertIn("End-to-end flows:", summary)
        self.assertIn("index.js [index.js:1]", summary)
        self.assertIn("->", summary)
        self.assertIn("LoginScreen.tsx", summary)

    def test_deterministic_regardless_of_input_order(self) -> None:
        forward = build_flow_graph(self.FILES).render_summary()
        backward = build_flow_graph(list(reversed(self.FILES))).render_summary()
        self.assertEqual(forward, backward)


# ---------------------------------------------------------------------------
# DB-backed + API integration
# ---------------------------------------------------------------------------


def _db_available() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _fake_vector(value: str) -> list[float]:
    import math

    vec = [0.0] * settings.embedding_dimensions
    lowered = value.lower()
    for token in lowered.split():
        padded = f"<{token}>"
        grams = {padded[i : i + 3] for i in range(len(padded) - 2)}
        for gram in grams:
            index = hash(gram) % settings.embedding_dimensions
            vec[index] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


FLOW_CHUNKS = [
    (
        "src/ui/LoginScreen.tsx",
        "export function LoginScreen() {\n  fetch('/api/login');\n  return <form />;\n}\n",
        1,
        4,
    ),
    (
        "server/routes/auth.js",
        "const authService = require('../services/authService');\n"
        "router.post('/api/login', loginHandler);\n",
        1,
        2,
    ),
    (
        "server/services/authService.js",
        "const { prisma } = require('../db/prisma');\n"
        "async function loginHandler(req) {\n  return prisma.user.findFirst();\n}\n",
        1,
        3,
    ),
    ("server/db/prisma.js", "const prisma = new PrismaClient();\nmodule.exports.prisma = prisma;\n", 1, 2),
]


@unittest.skipUnless(_db_available(), "PostgreSQL is not reachable")
class FlowServiceDbTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        (root / "src").mkdir()

        self.client = TestClient(app)
        response = self.client.post(
            "/api/repositories",
            json={"name": "flow-test", "path": str(root)},
        )
        self.assertEqual(response.status_code, 200)
        self.repository_id = uuid.UUID(response.json()["id"])

        with get_session() as session:
            for file_path, content, start, end in FLOW_CHUNKS:
                session.add(
                    CodeChunk(
                        repository_id=self.repository_id,
                        file_path=file_path,
                        content=content,
                        start_line=start,
                        end_line=end,
                        language="typescript",
                        embedding=_fake_vector(content),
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

    def test_build_graph_from_stored_chunks(self) -> None:
        with get_session() as session:
            graph = FlowService().build_graph(session, self.repository_id)
        http_edges = [e for e in graph.edges if e.kind == "http"]
        self.assertTrue(http_edges, "UI fetch must link to the registered route")
        chain_paths = [s.path for s in graph.chains[0].steps]
        self.assertEqual(chain_paths[0], "src/ui/LoginScreen.tsx")
        self.assertEqual(chain_paths[-1], "server/db/prisma.js")

    def _capture_prompt_and_chat(self, question: str) -> tuple[int, dict]:
        captured: list[str] = []

        from app.services.mock_provider import MockProvider

        original_generate = MockProvider.generate

        def spy_generate(self_provider, message: str) -> str:
            captured.append(message)
            return original_generate(self_provider, message)

        with unittest.mock.patch.object(MockProvider, "generate", spy_generate), \
             unittest.mock.patch.object(
                 Embedder, "embed_texts",
                 lambda self, texts: [_fake_vector(t) for t in texts],
             ), \
             unittest.mock.patch.object(settings, "llm_provider", "mock"):
            get_llm_service.cache_clear()
            response = self.client.post(
                "/api/chat", json={"message": question, "repository_id": str(self.repository_id)}
            )
            get_llm_service.cache_clear()
        return response.status_code, {"body": response.json(), "prompt": captured[0]}

    def test_chat_prompt_contains_flow_summary_with_honest_refs(self) -> None:
        # Mark the repository ready without running real ingestion.
        with get_session() as session:
            repo = session.get(Repository, self.repository_id)
            repo.status = "ready"

        status, payload = self._capture_prompt_and_chat("Explain the login flow end-to-end")
        self.assertEqual(status, 200)
        prompt = payload["prompt"]
        self.assertIn("REPOSITORY FLOW SUMMARY", prompt)
        self.assertIn("REPOSITORY ARCHITECTURE SUMMARY", prompt)
        self.assertIn("src/ui/LoginScreen.tsx", prompt)
        self.assertIn("server/db/prisma.js", prompt)
        self.assertIn("route /api/login", prompt)
        # Sources remain honest retrieved chunks.
        source_files = [s["file_path"] for s in payload["body"]["sources"]]
        self.assertTrue(source_files)
        self.assertTrue(all(f in dict.fromkeys(p for p, *_ in FLOW_CHUNKS) for f in source_files))

    def test_flow_analysis_failure_is_fail_open(self) -> None:
        with get_session() as session:
            repo = session.get(Repository, self.repository_id)
            repo.status = "ready"

        from app.services.mock_provider import MockProvider

        with unittest.mock.patch.object(
            FlowService, "build_graph", side_effect=RuntimeError("boom")
        ), \
             unittest.mock.patch.object(
                 Embedder, "embed_texts",
                 lambda self, texts: [_fake_vector(t) for t in texts],
             ), \
             unittest.mock.patch.object(settings, "llm_provider", "mock"):
            get_llm_service.cache_clear()
            response = self.client.post(
                "/api/chat",
                json={
                    "message": "How does data move from UI to database?",
                    "repository_id": str(self.repository_id),
                },
            )
            get_llm_service.cache_clear()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["answer"].strip())


if __name__ == "__main__":
    unittest.main()
