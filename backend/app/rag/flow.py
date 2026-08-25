"""Deterministic Data/API flow tracing over stored code chunks.

Builds a layered relationship graph (ui -> route -> controller -> service ->
repository -> storage) from three deterministic signal sources:

1. import edges resolved to project files (dotted Python modules, TS/JS
   relative paths, fully-qualified Kotlin/Java/Dart/Rust imports),
2. call-name edges: an identifier invoked in one file that is defined in
   exactly one other file,
3. HTTP edges: client requests (fetch/axios/httpx/dio/retrofit-style) whose
   URL path literal is registered by an API route in another file.

No LLM involvement; identical chunk sets always produce identical graphs.
Every node/edge carries file path (+line where available) so answers stay
honestly citable. Debugging and change-impact analysis are out of scope.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field, replace

STAGES = ("ui", "route", "controller", "service", "repository", "storage")
_STAGE_RANK = {stage: i for i, stage in enumerate(STAGES)}

MAX_CHAINS = 12
_MAX_CHAIN_DEPTH = 6

_CODE_EXT_PATTERN = re.compile(
    r"\.(py|ts|tsx|js|jsx|mjs|cjs|kt|kts|java|go|rs|dart)$", re.IGNORECASE
)

# --- definition extraction -------------------------------------------------

_DEF_PATTERNS: dict[str, list[str]] = {
    "py": [r"^\s*(?:async\s+)?def\s+(\w+)", r"^\s*class\s+(\w+)"],
    "kt": [r"(?:class|interface|object)\s+(\w+)", r"\bfun\s+(\w+)\s*\("],
    "kts": [],
    "java": [
        r"(?:class|interface|enum)\s+(\w+)",
        r"\bpublic\s+[\w<>\[\],\s]+\s+(\w+)\s*\(",
    ],
    "ts": [r"(?:export\s+)?(?:default\s+)?function\s+(\w+)", r"class\s+(\w+)",
            r"(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>"],
    "tsx": [r"(?:export\s+)?(?:default\s+)?function\s+(\w+)", r"class\s+(\w+)",
             r"(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>"],
    "js": [r"(?:export\s+)?(?:default\s+)?function\s+(\w+)", r"class\s+(\w+)",
            r"(?:exports\.|module\.exports\.)(\w+)\s*="],
    "jsx": [r"(?:export\s+)?(?:default\s+)?function\s+(\w+)", r"class\s+(\w+)"],
    "mjs": [r"(?:export\s+)?(?:default\s+)?function\s+(\w+)"],
    "cjs": [r"(?:exports\.|module\.exports\.)(\w+)\s*="],
    "go": [r"func\s+(?:\(\w+\s+\*?(\w+)\)\s*)?(\w+)\s*\("],
    "rs": [r"\bfn\s+(\w+)", r"(?:struct|enum|trait)\s+(\w+)"],
    "dart": [r"class\s+(\w+)", r"(?:^|\n)\s*(?:Future<[^>]*>|void|Widget|String|int|double|bool)\s+(\w+)\s*\("],
}

# --- role classification ----------------------------------------------------

_UI_SIGNALS = [
    r"@composable",
    r":\s*(?:app)?compatactivity\s*\(|:\s*componentactivity\s*\(|:\s*fragment\s*\(",
    r"extends\s+(?:stateless|stateful)widget",
    r"reactdom|createroot\(|</[a-z][\w.]*>",
    # React Native roots: component registration and navigation containers.
    r"appregistry\s*\.\s*registercomponent",
    r"navigationcontainer|@react-navigation",
]

# Canonical React Native startup files; promoted to ui roots in RN repos.
_RN_UI_ROOTS = frozenset(
    {"index.js", "index.ts", "index.android.js", "index.ios.js",
     "app.js", "app.jsx", "app.tsx"}
)
_RN_SIGNAL_PATTERN = re.compile(
    r"\"react-native\"\s*:|appregistry\s*\.\s*registercomponent|from ['\"]react-native['\"]"
)
_ROUTE_SIGNALS = [
    r"@(?:app|router|blueprint|api_view)\.",
    r"\brouter\s*=\s*APIRouter",
    r"@(?:restcontroller|controller)\b|@(?:get|post|put|delete)mapping",
    r"@(?:get|post|put|delete|patch)\s*\(\s*[\"']",  # retrofit-style endpoint declarations
    r"routing\s*\{|install\(routing\)",
    r"#\[(?:get|post|put|delete)\(",
    r"router\.(?:get|post|put|delete)\(",
    r"\.(?:get|post|put|delete)\(\s*[\"'][/]",
    r"\.(?:GET|POST|PUT|DELETE)\(\s*\"",
    r"handlefunc\(",
]
_SERVICE_SIGNALS = [
    r"@service\b|@injectable\b",
    r"class\s+\w*(service|usecase|interactor|viewmodel)\b",
    r"class\s+\w+\s*:\s*\w*viewmodel",
]
_REPOSITORY_SIGNALS = [
    r"@repository\b|@dao\b",
    r"class\s+\w*(repository|repo|dao)\b",
    r"interface\s+\w*(repository|dao)\b",
]

_STORAGE_SIGNALS = [
    r"session\.(?:execute|query)\(|create_engine\(|\.execute\(\s*[\"'](?:select|insert|update|delete)",
    r"gorm\.open|sqlx::|diesel::|sea_orm",
    r"prismaclient|schema\.prisma|\$queryraw",
    r"roomdatabase|@dao\b|sqliteopenhelper|firebasefirestore|hive\.openbox|sharedpreferences|androidx\.datastore",
    r"httpx\.|requests\.(?:get|post|put|delete)\(|axios\.|\bdio\b|retrofit|okhttp",
    r"redis\.(?:get|set|hget)|mongo(?:client|db)\.",
    # Retrofit-style endpoint declarations are external-service boundaries.
    r"@(?:get|post|put|delete|patch)\s*\(\s*[\"']",
]

_PATH_ROLE_PATTERNS = [
    (re.compile(r"(^|/)(screens?|views?|widgets?|components|pages|ui|fragments)(/|$)", re.I), "ui"),
    (re.compile(r"(^|/)(routes?|apis?|endpoints?|controllers?)(/|$)|controller\.py$|(controller)\.\w+$", re.I), None),
    # handled below because controllers map to two stages
]


def _classify_file(path: str, content_lower: str) -> set[str]:
    stages: set[str] = set()
    normalized = path.replace("\\", "/").lower()
    base = normalized.rsplit("/", 1)[-1]
    stem = re.sub(r"\.\w+$", "", base)

    if any(re.search(sig, content_lower) for sig in _UI_SIGNALS):
        stages.add("ui")
    if re.search(r"(^|/)(res/layout|layouts?)/|\.storyboard$|xib$", normalized):
        stages.add("ui")
    if re.search(r"screens?|widgets?|components|views?/", normalized) and _CODE_EXT_PATTERN.search(normalized):
        stages.add("ui")

    if any(re.search(sig, content_lower) for sig in _ROUTE_SIGNALS):
        stages.add("route")
    if re.search(r"(^|/)(routes?|apis?|endpoints?|controllers?)(/|$)", normalized):
        stages.add("route")
        stages.add("controller")

    if "controller" in stem or re.search(r"controller", content_lower):
        stages.add("controller")

    if any(re.search(sig, content_lower) for sig in _SERVICE_SIGNALS):
        stages.add("service")
    if re.search(r"(^|/)(services?|usecases?)($|/)|service\.py$|(service)\.\w+$|viewmodel", normalized):
        stages.add("service")

    if any(re.search(sig, content_lower) for sig in _REPOSITORY_SIGNALS):
        stages.add("repository")
    if re.search(r"repositor(y|ies)|(^|/)daos?(^|/)|dao\.py$|(dao|repository)\.\w+$|(^|/)store(s)?(/|$)", normalized):
        stages.add("repository")

    if any(re.search(sig, content_lower) for sig in _STORAGE_SIGNALS):
        stages.add("storage")
    return stages


# --- data structures ---------------------------------------------------------

@dataclass(frozen=True)
class FlowNode:
    path: str
    stages: tuple[str, ...]
    defines: tuple[str, ...] = ()

    @property
    def best_stage(self) -> str | None:
        ranked = sorted(self.stages, key=lambda s: _STAGE_RANK[s])
        return ranked[0] if ranked else None


@dataclass(frozen=True)
class FlowEndpoint:
    path: str
    line: int | None
    name: str


@dataclass(frozen=True)
class FlowEdge:
    source: FlowEndpoint
    target: FlowEndpoint
    kind: str  # "import" | "call" | "http"


@dataclass(frozen=True)
class FlowChain:
    steps: tuple[FlowEndpoint, ...]  # strictly increasing stage ranks

    @property
    def length_ranks(self) -> int:
        return sum(1 for s in self.steps if s.name)


class FlowGraph:
    def __init__(
        self,
        nodes: list[FlowNode],
        edges: list[FlowEdge],
        chains: list[FlowChain],
        route_paths: list[tuple[str, str, int | None]],
    ) -> None:
        self.nodes = nodes
        self.edges = edges
        self.chains = chains
        self.route_paths = route_paths  # (path, route_path_literal, line)

    def render_summary(self, max_chars: int = 1800) -> str:
        if not self.edges and not self.chains:
            return ""
        lines: list[str] = []
        used = 0
        if self.chains:
            lines.append("End-to-end flows:")
            used += len(lines[-1]) + 1
            for chain in self.chains[:MAX_CHAINS]:
                text = " -> ".join(
                    f"{step.name} [{step.path}:{step.line}]" if step.line
                    else f"{step.name} [{step.path}]"
                    for step in chain.steps
                )
                if used + len(text) > max_chars:
                    break
                lines.append(f"- {text}")
                used += len(text) + 1
        elif self.edges:
            lines.append("Cross-file relationships:")
            used += len(lines[-1]) + 1
            for edge in self.edges[:MAX_CHAINS]:
                s, t = edge.source, edge.target
                text = (
                    f"{s.name} [{s.path}:{s.line}] -{edge.kind}-> "
                    f"{t.name} [{t.path}:{t.line}]"
                )
                if used + len(text) > max_chars:
                    break
                lines.append(f"- {text}")
                used += len(text) + 1
        header_stats = (
            f"{len(self.chains)} flow(s), {len(self.edges)} relationship(s)"
        )
        if used + len(header_stats) <= max_chars + 40:
            lines.append(header_stats)
        return "\n".join(lines)


# --- helpers -----------------------------------------------------------------

_CALL_STOPWORDS = frozenset(
    """print range len str int float dict list set tuple open super isinstance type
    sorted enumerate zip map filter max min sum abs round bool bytes input format
    getattr setattr hasattr repr hash id iter next vars dir staticmethod classmethod
    property repr exit require console log error warn info debug json parse stringify
    promise math object array number boolean string symbol date regexp error type
    make new append copy delete close panic recover println printf sprintf scanf emit
    commit rollback flush refresh add remove get set post put delete patch use listen
    run start stop init setup teardown test expect describe beforeafter each""".split()
)

_NAME_TOKEN = re.compile(r"\b([A-Za-z_]\w{3,40})\s*\(")
_MEMBER_CALL_TOKEN = re.compile(r"\b([a-z_]\w*)\.([A-Za-z_]\w{2,40})\s*\(")
# Kotlin/Dart/Python style "name: Type" declarations (params, vals, fields).
_TYPED_DECLARATION = re.compile(r"\b([a-z_]\w{1,30})\s*:\s*([A-Z]\w{2,40})\b")
# "name = new Type()" constructor assignment (Java/JS/TS/Dart).
_CTOR_ASSIGNMENT = re.compile(r"\b([a-z_]\w{1,30})\s*=\s*new\s+([A-Z]\w{2,40})\b")
_URL_PATH_LITERAL = re.compile(r"[\"'](/(?:[\w\-./:{}]+))[\"']")
_CLIENT_URL_LITERAL = re.compile(
    r"""(?:fetch|axios(?:\.\w+)?|httpx\.|requests\.|dio)\s*\(\s*["'`](/[^"'`]+)["'`]""",
    re.IGNORECASE,
)
_ROUTE_DECLARATIONS = [
    re.compile(r"@(?:app|router|blueprint)\.(?:get|post|put|delete|patch)\(\s*[\"']([^\"']+)", re.I),
    re.compile(r"\b(?:app|router)\.(?:get|post|put|delete|patch|use)\(\s*[\"'`]([^\"'`]+)", re.I),
    re.compile(r"@(?:Get|Post|Put|Delete|Request)Mapping\s*\(?\s*(?:value\s*=\s*)?[\"']?([^\"')]*)"),
    re.compile(r"\.(?:GET|POST|PUT|DELETE)\(\s*\"([^\"]+)\"", re.I),
    re.compile(r"#\[(?:get|post|put|delete)\(\s*\"([^\"]+)\"\)", re.I),
]


def _extract_definitions(path: str, content: str) -> dict[str, int]:
    ext_match = _CODE_EXT_PATTERN.search(path.lower())
    if not ext_match:
        return {}
    ext = ext_match.group(1)
    names: dict[str, int] = {}
    for pattern in _DEF_PATTERNS.get(ext, []):
        for match in re.finditer(pattern, content, re.MULTILINE):
            name = next((g for g in reversed(match.groups()) if g), None)
            if not name or name in names:
                continue
            names[name] = content.count("\n", 0, match.start(1)) + 1
    return names


def _extract_route_paths(content: str) -> list[tuple[str, int | None]]:
    found: list[tuple[str, int | None]] = []
    seen: set[str] = set()
    for pattern in _ROUTE_DECLARATIONS:
        for match in pattern.finditer(content):
            route = match.group(1).strip()
            if not route.startswith("/") or route in seen:
                continue
            seen.add(route)
            found.append((route, content.count("\n", 0, match.start()) + 1))
    return found


def _extract_client_urls(content: str) -> list[tuple[str, int]]:
    results: list[tuple[str, int]] = []
    for match in _CLIENT_URL_LITERAL.finditer(content):
        url = match.group(1)
        results.append((url.rstrip("/"), content.count("\n", 0, match.start()) + 1))
    # Plain fetch("...") style URLs not caught by the client-specific form.
    for match in re.finditer(r"\bfetch\s*\(\s*[\"'`](/[^\"'`]+)[\"'`]", content, re.I):
        url = match.group(1).rstrip("/")
        if all(existing != url for existing, _ in results):
            results.append((url, content.count("\n", 0, match.start()) + 1))
    return results


def _build_import_index(files: list[tuple[str, str]]) -> dict[str, str]:
    """Map candidate module suffixes -> canonical project file path."""
    index: dict[str, str] = {}
    for path, _content in files:
        normalized = path.replace("\\", "/")
        stem = re.sub(r"\.\w+$", "", normalized)
        segments = stem.split("/")
        for size in (1, 2, 3):
            if len(segments) >= size:
                key = "/".join(segments[-size:])
                index.setdefault(key.lower(), normalized)
                index.setdefault(key.replace("/", ".").lower(), normalized)
    return index


_IMPORT_PATTERNS = [
    (r"\.py$", re.compile(r"^from\s+([\w.]+)\s+import|^import\s+([\w.]+)", re.MULTILINE)),
    (r"\.(ts|tsx)$", re.compile(r"""from\s+["'](\.[^"']+)["']""")),
    (r"\.(js|jsx|mjs|cjs)$", re.compile(r"""(?:from\s+|require\(\s*)["'](\.[^"']+)["']""")),
    (r"\.(kt|java)$", re.compile(r"^\s*import\s+([\w.]+)", re.MULTILINE)),
    (r"\.dart$", re.compile(r"""import\s+['"](package:[^/]+/(.+?)|(\.[^'"]+))['"]""")),
    (r"\.rs$", re.compile(r"\buse\s+(crate::[\w:]+)|(?:^|\n)\s*mod\s+(\w+)\s*;")),
]


def _candidate_keys(token: str) -> list[str]:
    token = token.strip().strip(";").replace("\\", "/")
    keys = [token.lower()]
    parts = token.split(".")
    for size in (1, 2, 3):
        if len(parts) >= size:
            joined = "/".join(parts[-size:])
            keys.append(joined.lower())
            keys.append(joined.replace("/", ".").lower())
    return keys


def _extract_import_edges(
    files: list[tuple[str, str]],
    index: dict[str, str],
) -> list[FlowEdge]:
    edges: list[FlowEdge] = []
    seen: set[tuple[str, str]] = set()
    path_set = {p.replace("\\", "/") for p, _ in files}
    for path, content in files:
        normalized = path.replace("\\", "/")
        lowered = normalized.lower()
        for name_filter, pattern in _IMPORT_PATTERNS:
            if not re.search(name_filter, lowered):
                continue
            for match in pattern.finditer(content):
                groups = [g for g in match.groups() if g]
                if not groups:
                    continue
                token = groups[-1]
                line = content.count("\n", 0, match.start()) + 1
                target: str | None = None
                if token.startswith("."):
                    base_dir = posixpath.dirname(normalized)
                    resolved = posixpath.normpath(posixpath.join(base_dir, token))
                    stem = re.sub(r"\.\w+$", "", resolved)
                    for cand in (
                        stem, stem + ".py", stem + ".ts", stem + ".tsx",
                        stem + ".js", stem + ".jsx", stem + ".dart",
                        stem + ".kt", stem + ".java",
                        stem + "/index.ts", stem + "/index.js",
                    ):
                        if cand in path_set:
                            target = cand
                            break
                else:
                    for key in _candidate_keys(token):
                        hit = index.get(key)
                        if hit and hit != normalized:
                            target = hit
                            break
                if not target or target == normalized:
                    continue
                key = (normalized, target)
                if key in seen:
                    continue
                seen.add(key)
                stem_name = target.replace("\\", "/").rsplit("/", 1)[-1]
                stem_name = re.sub(r"\.\w+$", "", stem_name) or stem_name
                edges.append(
                    FlowEdge(
                        source=FlowEndpoint(normalized, line, posixpath.basename(stem_name)),
                        target=FlowEndpoint(target, 1, stem_name),
                        kind="import",
                    )
                )
    return edges


def _local_var_types(content: str) -> dict[str, str]:
    """Map receiver variable names to declared/constructed type names."""
    var_types: dict[str, str] = {}
    for match in _TYPED_DECLARATION.finditer(content):
        var_types.setdefault(match.group(1), match.group(2))
    for match in _CTOR_ASSIGNMENT.finditer(content):
        var_types.setdefault(match.group(1), match.group(2))
    return var_types


def _extract_call_edges(
    files: list[tuple[str, str]],
    definitions: dict[str, dict[str, int]],
) -> list[FlowEdge]:
    owner: dict[str, tuple[str, int]] = {}
    ambiguous: set[str] = set()
    for path, names in definitions.items():
        normalized = path.replace("\\", "/")
        for name, line in names.items():
            if name in owner:
                ambiguous.add(name)
            else:
                owner[name] = (normalized, line)

    edges: list[FlowEdge] = []
    seen: set[tuple[str, str]] = set()

    def add_edge(
        source_path: str, line: int, label: str,
        target_name: str, kind_note: str = "",
    ) -> None:
        hit = owner.get(target_name)
        if not hit:
            return
        source_normalized = source_path.replace("\\", "/")
        if hit[0] == source_normalized:
            return
        key = (source_normalized, hit[0] + ":" + target_name)
        if key in seen:
            return
        seen.add(key)
        edges.append(
            FlowEdge(
                source=FlowEndpoint(source_normalized, line, label),
                target=FlowEndpoint(hit[0], hit[1], target_name),
                kind="call",
            )
        )

    for path, content in files:
        normalized = path.replace("\\", "/")
        var_types = _local_var_types(content)

        # Member calls resolved through the receiver's declared type:
        # "viewModel.login()" links to the file defining LoginViewModel.
        for match in _MEMBER_CALL_TOKEN.finditer(content):
            receiver, method = match.group(1), match.group(2)
            type_name = var_types.get(receiver)
            if type_name and type_name not in ambiguous:
                add_edge(normalized, content.count("\n", 0, match.start()) + 1,
                         f"{receiver}.{method}", type_name)

        # Plain call-name matching against uniquely-defined symbols.
        for match in _NAME_TOKEN.finditer(content):
            name = match.group(1)
            if name in _CALL_STOPWORDS or name in ambiguous:
                continue
            add_edge(normalized, content.count("\n", 0, match.start()) + 1, name, name)
    return edges


def _extract_http_edges(files: list[tuple[str, str]]) -> list[FlowEdge]:
    route_registry: dict[str, tuple[str, int | None]] = {}
    for path, content in files:
        normalized = path.replace("\\", "/")
        for route, line in _extract_route_paths(content):
            route_registry.setdefault(route, (normalized, line))

    edges: list[FlowEdge] = []
    seen: set[tuple[str, str]] = set()
    for path, content in files:
        normalized = path.replace("\\", "/")
        for url, line in _extract_client_urls(content):
            hit = route_registry.get(url)
            if not hit or hit[0] == normalized:
                continue
            key = (normalized, hit[0] + ":" + url)
            if key in seen:
                continue
            seen.add(key)
            edges.append(
                FlowEdge(
                    source=FlowEndpoint(normalized, line, f"request {url}"),
                    target=FlowEndpoint(hit[0], hit[1], f"route {url}"),
                    kind="http",
                )
            )
    return edges


def _build_chains(nodes_by_path: dict[str, FlowNode], edges: list[FlowEdge]) -> list[FlowChain]:
    adjacency: dict[str, list[FlowEdge]] = {}
    for edge in edges:
        adjacency.setdefault(edge.source.path, []).append(edge)

    entry_paths = [
        path
        for path, node in nodes_by_path.items()
        if node.best_stage in ("ui", "route") or "ui" in node.stages or "route" in node.stages
    ]

    chains: list[list[FlowEndpoint]] = []

    def walk(path: str, trail: list[FlowEndpoint], visited: set[str]) -> None:
        if len(trail) >= _MAX_CHAIN_DEPTH:
            chains.append(tuple(trail))
            return
        extended = False
        current_stage = nodes_by_path[path].best_stage
        current_rank = _STAGE_RANK.get(current_stage, -1)
        for edge in sorted(adjacency.get(path, []), key=lambda e: e.target.path):
            target_node = nodes_by_path.get(edge.target.path)
            if target_node is None:
                continue
            target_rank = _STAGE_RANK.get(target_node.best_stage, -1)
            # Monotonic layering, with two honest exceptions: HTTP hops and
            # terminal external/storage boundaries (e.g. Retrofit interfaces)
            # may sit at any layer.
            downward = target_rank < current_rank
            if downward and edge.kind != "http" and "storage" not in target_node.stages:
                continue
            if edge.target.path in visited and target_rank <= current_rank:
                continue
            extended = True
            walk(edge.target.path, trail + [edge.target], visited | {edge.target.path})
        if not extended and len(trail) >= 2:
            chains.append(tuple(trail))

    for entry in sorted(set(entry_paths)):
        node = nodes_by_path[entry]
        walk(entry, [FlowEndpoint(entry, 1, entry.rsplit("/", 1)[-1])], {entry})

    unique: dict[tuple, FlowChain] = {}
    for steps in chains:
        if len(steps) < 2:
            continue
        chain = FlowChain(steps=tuple(steps))
        unique.setdefault(chain.steps, chain)

    def sort_key(chain: FlowChain):
        ranks = [_STAGE_RANK.get(_best(nodes_by_path, step.path), 9) for step in chain.steps]
        return (-len(chain.steps), ranks, chain.steps[0].path)

    ordered = sorted(unique.values(), key=sort_key)
    return ordered


def _best(nodes_by_path: dict[str, FlowNode], path: str) -> str | None:
    node = nodes_by_path.get(path)
    return node.best_stage if node else None


def build_flow_graph(files: list[tuple[str, str]]) -> FlowGraph:
    """Build the deterministic flow graph from (file_path, content) pairs."""
    files = sorted(
        ((p.replace("\\", "/"), c) for p, c in files if c is not None),
        key=lambda pair: pair[0],
    )

    definitions: dict[str, dict[str, int]] = {}
    nodes_by_path: dict[str, FlowNode] = {}
    route_paths: list[tuple[str, str, int | None]] = []

    for path, content in files:
        lowered = content.lower()
        definitions[path] = _extract_definitions(path, content)
        stages = _classify_file(path, lowered)
        nodes_by_path[path] = FlowNode(
            path=path, stages=tuple(sorted(stages, key=lambda s: _STAGE_RANK[s])),
            defines=tuple(sorted(definitions[path])),
        )
        for route, line in _extract_route_paths(content):
            route_paths.append((path, route, line))

    # In React Native repos the canonical startup files are UI roots even
    # when they carry no other ui signal (e.g. a bare index.js registration).
    is_rn = any(_RN_SIGNAL_PATTERN.search(c.lower()) for _p, c in files)
    if is_rn:
        for path, node in list(nodes_by_path.items()):
            if path.rsplit("/", 1)[-1].lower() not in _RN_UI_ROOTS:
                continue
            stages = set(node.stages) | {"ui"}
            nodes_by_path[path] = replace(
                node,
                stages=tuple(sorted(stages, key=lambda s: _STAGE_RANK[s])),
            )

    index = _build_import_index(files)
    edges = (
        _extract_import_edges(files, index)
        + _extract_call_edges(files, definitions)
        + _extract_http_edges(files)
    )
    # Deduplicate parallel edges keeping priority: http > call > import.
    priority = {"http": 0, "call": 1, "import": 2}
    best_edge: dict[tuple[str, str], FlowEdge] = {}
    for edge in edges:
        key = (edge.source.path, edge.target.path)
        existing = best_edge.get(key)
        if existing is None or priority[edge.kind] < priority[existing.kind]:
            best_edge[key] = edge

    final_edges = sorted(best_edge.values(), key=lambda e: (e.source.path, e.target.path))
    chains = _build_chains(nodes_by_path, final_edges)
    return FlowGraph(
        nodes=[nodes_by_path[p] for p in sorted(nodes_by_path)],
        edges=final_edges,
        chains=chains,
        route_paths=sorted(route_paths),
    )
