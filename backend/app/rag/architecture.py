"""Deterministic repository-architecture analysis.

Scans file paths and contents (already stored as code chunks) with curated,
high-precision regex tables to identify tech stack, entry points, modules,
API routes, services, data storage, external integrations, authentication
and important config/build files across Kotlin, Java, JavaScript/TypeScript,
Python, Go, Rust and Dart.

No LLM involvement: the output is fully deterministic given the same chunk
set, and every finding carries a source reference (file path + line when
available) so answers remain citable.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# Sections are reported in this order.
SECTION_ORDER = (
    "tech_stack",
    "entry_points",
    "modules",
    "apis",
    "services",
    "data_storage",
    "integrations",
    "auth",
    "config_files",
)

_MAX_FINDINGS_PER_SECTION = 12

_CODE_EXTENSION_PATTERN = re.compile(
    r"\.(py|ts|tsx|js|jsx|mjs|cjs|kt|kts|java|go|rs|dart|swift|scala|rb|php|cs|c|cpp|h|hpp|sql|sh|proto|graphql)$",
    re.IGNORECASE,
)

_LANGUAGE_LABELS = {
    "py": "Python",
    "ts": "TypeScript",
    "tsx": "TypeScript/React",
    "js": "JavaScript",
    "jsx": "JavaScript/React",
    "mjs": "JavaScript",
    "cjs": "JavaScript",
    "kt": "Kotlin",
    "kts": "Gradle KTS",
    "java": "Java",
    "go": "Go",
    "rs": "Rust",
    "dart": "Dart",
    "swift": "Swift",
    "scala": "Scala",
    "rb": "Ruby",
    "php": "PHP",
    "cs": "C#",
}

# ---------------------------------------------------------------------------
# Detection tables: (pattern, label). Patterns run case-insensitively over
# each file's content; multiline where noted.
# ---------------------------------------------------------------------------

_STACK_FILE_MARKERS: list[tuple[str, str, str]] = [
    # (filename regex, content regex or "" for presence-only, label)
    ("package\\.json$", '"react"|\'react\'|from ["\']react', "React"),
    ("package\\.json$", '"vue"|\'vue\'|from ["\']vue', "Vue"),
    ("package\\.json$", '"next"|\'next\'|from ["\']next', "Next.js"),
    ("package\\.json$", '"express"|require\\(["\']express|from ["\']express', "Express"),
    ("package\\.json$", '"fastify"|from ["\']fastify', "Fastify"),
    ("package\\.json$", '"@angular/core"', "Angular"),
    ("package\\.json$", '"svelte"', "Svelte"),
    ("package\\.json$", '"react-native"', "React Native"),
    (r"\.(js|mjs|cjs)$", r"require\(['\"]express['\"]\)|from ['\"]express['\"]", "Express"),
    (r"\.(ts|tsx)$", r"from ['\"]express['\"]|require\(['\"]express['\"]\)", "Express"),
    (r"\.(js|ts|tsx)$", r"from ['\"]@nestjs/common['\"]|@nestjs/factory", "NestJS"),
    ("requirements.*\\.txt$|pyproject\\.toml$|Pipfile$", "fastapi", "FastAPI"),
    ("requirements.*\\.txt$|pyproject\\.toml$|Pipfile$", "[Ff]lask", "Flask"),
    ("requirements.*\\.txt$|pyproject\\.toml$|Pipfile$", "django", "Django"),
    ("go\\.mod$", "", "Go modules"),
    ("Cargo\\.toml$", "", "Rust/Cargo"),
    ("Cargo\\.toml$", "actix", "Actix Web"),
    ("Cargo\\.toml$", "axum", "Axum"),
    ("Cargo\\.toml$", "rocket", "Rocket"),
    ("pubspec\\.yaml$", "", "Flutter/Dart"),
    ("build\\.gradle(\\.kts)?$", "compose", "Jetpack Compose"),
    ("Podfile$", "", "CocoaPods"),
]


def _detect_stack(files: list[tuple[str, str]]) -> list["ArchitectureFinding"]:
    findings: dict[str, ArchitectureFinding] = {}
    ext_counts: Counter[str] = Counter()
    for path, _content in files:
        match = _CODE_EXTENSION_PATTERN.search(path)
        if match:
            ext_counts[match.group(1).lower()] += 1

    ranked = sorted(ext_counts.items(), key=lambda kv: -kv[1])[:5]
    for ext, count in ranked:
        label = _LANGUAGE_LABELS.get(ext, ext)
        findings[label] = ArchitectureFinding(
            label=f"{label} ({count} file{'s' if count != 1 else ''})",
            detail="language census",
            source_path="(repository files)",
            line=None,
        )

    for path, content in files:
        for name_pattern, marker, label in _STACK_FILE_MARKERS:
            if label in findings:
                continue
            if not re.search(name_pattern, path, re.IGNORECASE):
                continue
            if marker and not re.search(marker, content):
                continue
            findings[label] = ArchitectureFinding(
                label=label,
                detail="detected in build/manifest metadata",
                source_path=path,
                line=1,
            )
    return list(findings.values())


_ENTRY_POINT_PATTERNS: list[tuple[str, str, str]] = [
    # (filename filter regex or "", content regex, label template over groups)
    (r"\.py$", r"if __name__ == ['\"]__main__['\"]", "__main__ guard"),
    (r"\.py$", r"FastAPI\(", "FastAPI app creation"),
    (r"\.py$", r"uvicorn\.run\(", "uvicorn server start"),
    (r"\.(kt|kts)$", r"(\w+)\s*:\s*Application\s*\(", "{0} : Application()"),
    (r"\.kt$", r"class\s+(\w+)\s*:\s*(?:(?:App)?CompatActivity|ComponentActivity)\s*\(", "{0} activity class"),
    (r"\.java$", r"@SpringBootApplication", "Spring Boot application class"),
    (r"\.java$", r"public\s+static\s+void\s+main\s*\(", "public static void main"),
    (r"\.(tsx?|jsx?)$", r"createRoot\(|ReactDOM\.render\(", "React DOM mount"),
    (r"\.(tsx?|jsx?)$", r"AppRegistry\s*\.\s*registerComponent\s*\(\s*['\"]([^'\"]+)['\"]", "{0} registered via AppRegistry"),
    (r"\.(tsx?|jsx?)$", r"AppRegistry\s*\.\s*registerComponent\s*\(", "React Native AppRegistry registration"),
    (r"\.(tsx?|jsx?)$", r"<NavigationContainer|from ['\"]@react-navigation", "React Navigation initialization"),
    (r"\.(tsx?|jsx?)$", r"\.listen\s*\(", "HTTP server listen()"),
    (r"(^|/)main\.go$", r"^package main$", "Go main package"),
    (r"(^|/)main\.go$", r"func\s+main\s*\(", "func main()"),
    (r"src/main\.rs$|^src/bin/", r"fn\s+main\s*\(", "Rust fn main"),
    (r"\.dart$", r"void\s+main\s*\(|runApp\s*\(", "Dart main / runApp"),
]

_MANIFEST_ENTRY_PATTERN = re.compile(r"<activity[^>]*android:name=\"([^\"]+)\"")

_RN_ENTRY_BASENAMES = frozenset(
    {"index.js", "index.ts", "index.android.js", "index.ios.js",
     "App.js", "App.jsx", "App.tsx"}
)
_RN_REPO_PATTERN = re.compile(r"\"react-native\"\s*:|appregistry\s*\.\s*registercomponent|from ['\"]react-native['\"]")


def _is_react_native_repo(files: list[tuple[str, str]]) -> bool:
    for path, content in files:
        lowered = content.lower()
        if path.lower().endswith("package.json") and '"react-native"' in lowered:
            return True
        if _RN_REPO_PATTERN.search(lowered):
            return True
    return False


def _rn_entry_files(files: list[tuple[str, str]]) -> list["ArchitectureFinding"]:
    """Canonical React Native entry files, reported only for RN repos."""
    if not _is_react_native_repo(files):
        return []
    chosen: dict[str, str] = {}
    for path in sorted(p for p, _c in files):
        normalized = path.replace("\\", "/")
        name = normalized.rsplit("/", 1)[-1]
        if name not in _RN_ENTRY_BASENAMES:
            continue
        current = chosen.get(name)
        if current is None or len(normalized) < len(current) or (
            len(normalized) == len(current) and normalized < current
        ):
            chosen[name] = normalized
    return [
        ArchitectureFinding(
            label=f"React Native entry file {name}",
            detail="canonical RN startup file",
            source_path=path,
            line=1,
        )
        for name, path in sorted(chosen.items())
    ]


def _detect_entry_points(files: list[tuple[str, str]]) -> list["ArchitectureFinding"]:
    return (
        _run_patterns(_ENTRY_POINT_PATTERNS, files)
        + _manifest_activities(files)
        + _rn_entry_files(files)
    )


def _manifest_activities(files: list[tuple[str, str]]) -> list["ArchitectureFinding"]:
    findings: list[ArchitectureFinding] = []
    seen: set[str] = set()
    for path, content in files:
        if not path.endswith("AndroidManifest.xml"):
            continue
        for match in _MANIFEST_ENTRY_PATTERN.finditer(content):
            name = match.group(1)
            short = name.rsplit(".", 1)[-1]
            key = (path, name)
            if key in seen:
                continue
            seen.add(key)
            line = content.count("\n", 0, match.start()) + 1
            findings.append(
                ArchitectureFinding(
                    label=f"{short} declared activity",
                    detail=name,
                    source_path=path,
                    line=line,
                )
            )
    return findings


_API_ROUTE_PATTERNS: list[tuple[str, str, str]] = [
    (r"\.py$", r"@(?:app|router|blueprint)\.(get|post|put|delete|patch)\(\s*[\"']([^\"']+)", "{0} {1}"),
    (r"\.py$", r"APIRouter\(\s*prefix=[\"']([^\"']+)", "router prefix {0}"),
    (r"\.(tsx?|jsx?|mjs|cjs)$", r"\b(?:app|router)\.(get|post|put|delete|patch|use)\(\s*[\"'`]([^\"'`]+)", "{0} {1}"),
    (r"\.java$", r"@(Get|Post|Put|Delete|Request)Mapping\s*(?:\(\s*(?:value\s*=\s*)?[\"']([^\"']*))?", "@{0}{1} mapping"),
    (r"\.kt$", r"\b(get|post|put|delete|route)\(\s*\"([^\"]+)\"", "{0} \"{1}\" (Ktor route)"),
    (r"\.go$", r"\.(GET|POST|PUT|DELETE|HandleFunc)\(\s*\"([^\"]+)\"", "{0} \"{1}\""),
    (r"\.rs$", r"#\[(get|post|put|delete)\(\s*\"([^\"]+)\"\)\]", "{0} \"{1}\" (actix)"),
    (r"\.dart$", r"router\.(get|post|put|delete)\(\s*['\"]([^'\"]+)", "{0} {1} (shelf/router)"),
]

_SERVICE_NAME_PATTERN = re.compile(r"(\w+(?:Service|Repository|UseCase|Interactor|Controller))\b")
_SERVICE_ANNOTATION_PATTERNS = [
    ("@Service", "Spring @Service"),
    ("@RestController", "Spring @RestController"),
    ("@Injectable", "NestJS injectable"),
    ("@Component", "component bean"),
]
_STORAGE_MARKERS: list[tuple[str, str]] = [
    (r"sqlalchemy", "SQLAlchemy ORM"),
    (r"psycopg|pgvector", "PostgreSQL"),
    (r"\bsqlite3?\b", "SQLite"),
    (r"\bmongo(?:db|ose)\b", "MongoDB"),
    (r"\bredis\b", "Redis"),
    (r"elasticsearch|opensearch", "Elasticsearch/OpenSearch"),
    (r"@database\s*\(|roomdatabase|androidx\.room", "Room (Android SQLite)"),
    (r"sqliteopenhelper", "SQLiteOpenHelper"),
    (r"datastore<|androidx\.datastore", "Jetpack DataStore"),
    (r"sharedpreferences", "SharedPreferences"),
    (r"firebasefirestore|cloud_firestore", "Cloud Firestore"),
    (r"hive\.openbox|\bhive\b.*flutter", "Hive (Flutter)"),
    (r"\bisar\b", "Isar DB"),
    (r"schema\.prisma$|from [\"']@prisma|prismaclient", "Prisma ORM"),
    (r"gorm\.(open|automigrate)", "GORM"),
    (r"\bsqlx\b", "sqlx"),
    (r"diesel::|embed_migrations", "Diesel ORM"),
    (r"sea_orm|sea-orm", "SeaORM"),
    (r"alembic", "Alembic migrations"),
    (r"postgres(?:ql)?://|postgres_", "PostgreSQL connection"),
    (r"mysql://|mysql_", "MySQL connection"),
    (r"mongodb(?:\+srv)?://", "MongoDB connection"),
    (r"redis://", "Redis connection"),
]

_URL_PATTERN = re.compile(r"https?://([a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9])")
_IGNORED_URL_HOSTS = {
    "localhost", "127.0.0.1", "example.com", "www.w3.org", "schemas.android.com",
    "schemas.microsoft.com", "maven.apache.org", "gradle.org", "developer.android.com",
    "www.googleapis.com", "fonts.googleapis.com", "fonts.gstatic.com",
    "xml.apache.org", "www.springframework.org", "github.com", "raw.githubusercontent.com",
}
_INTEGRATION_SDK_MARKERS: list[tuple[str, str]] = [
    (r"\bretrofit2?\b|retrofit\.builder", "Retrofit HTTP client"),
    (r"\bokhttp\b", "OkHttp client"),
    (r"\baxios\b", "axios HTTP client"),
    (r"\bfetch\(", "Fetch API usage"),
    (r"\bhttpx\b", "httpx client"),
    (r"\brequests\.(get|post|put|delete)\(", "requests client"),
    (r"\bdio\b.*dio\(|package:dio", "Dio client (Dart)"),
    (r"\bgrpc\b", "gRPC"),
    (r"\bfirebase\b|firebaseapp|com\.google\.firebase", "Firebase"),
    (r"\bstripe\b", "Stripe"),
    (r"\btwilio\b", "Twilio"),
    (r"\bsendgrid\b", "SendGrid"),
    (r"\bkafka\b", "Kafka"),
    (r"\brabbitmq\b|amqp://", "RabbitMQ"),
]

_AUTH_MARKERS: list[tuple[str, str]] = [
    (r"\bjwt\b|jsonwebtoken|jwtdecoder|io\.jsonwebtoken", "JWT tokens"),
    (r"\boauth2?\b", "OAuth"),
    (r"\boidc\b|openid", "OpenID Connect"),
    (r"passport\.initialize|passport-jwt|passport-local", "Passport.js auth"),
    (r"spring-boot-starter-security|securityfilterchain|websecurityconfigureradapter|spring:\s*\n\s*security:", "Spring Security"),
    (r"@preauthorize|@secured\(", "Method security annotations"),
    (r"firebaseauth|firebase_auth", "Firebase Authentication"),
    (r"install\(authentication\)|ktor.*auth", "Ktor authentication"),
    (r"\bbcrypt\b|\bargon2\b", "Password hashing"),
    (r"authorizehttpservletrequests|authorizerequests", "Request authorization rules"),
    (r"api_key|apikey", "API keys in configuration"),
    (r"authorization[\"':=]+ ?bearer", "Bearer token usage"),
]

_CONFIG_FILE_NAMES = frozenset(
    """package.json package-lock.json yarn.lock pnpm-lock.yaml tsconfig.json vite.config.ts
    vite.config.js webpack.config.js next.config.js angular.json nest-cli.json requirements.txt
    pyproject.toml setup.py Pipfile alembic.ini go.mod go.sum Cargo.toml pubspec.yaml
    build.gradle.kts build.gradle settings.gradle.kts settings.gradle AndroidManifest.xml
    Info.plist Dockerfile docker-compose.yml docker-compose.yaml .env.example application.yml
    application.yaml application.properties Makefile CMakeLists.txt Podfile Gemfile
    gradle.properties""".split()
)

_MODULE_STOP_SEGMENTS = frozenset(
    {"src", "main", "java", "kotlin", "lib", "app", "sources", "test", "tests",
     "androidTest", "bin", "pkg", "internal"}
)


@dataclass(frozen=True)
class ArchitectureFinding:
    label: str
    detail: str
    source_path: str
    line: int | None = None


@dataclass(frozen=True)
class ArchitectureReport:
    sections: dict[str, list[ArchitectureFinding]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, list[dict]]:
        return {
            section: [
                {
                    "label": f.label,
                    "detail": f.detail,
                    "source_path": f.source_path,
                    "line": f.line,
                }
                for f in findings
            ]
            for section, findings in self.sections.items()
        }

    def render_digest(self, max_chars: int = 2000) -> str:
        """Compact text rendering for RAG prompt injection."""
        titles = {
            "tech_stack": "Tech stack",
            "entry_points": "Entry points",
            "modules": "Major modules/packages",
            "apis": "API routes",
            "services": "Services",
            "data_storage": "Data/storage",
            "integrations": "External integrations",
            "auth": "Authentication",
            "config_files": "Config/build files",
        }
        lines: list[str] = []
        used = 0
        for section in SECTION_ORDER:
            findings = self.sections.get(section, [])
            if not findings:
                continue
            items: list[str] = []
            for f in findings:
                if f.source_path == "(repository files)":
                    items.append(f.label)
                else:
                    ref = f"{f.source_path}:{f.line}" if f.line else f.source_path
                    suffix = f" ({f.detail})" if f.detail and f.detail != "language census" else ""
                    items.append(f"{f.label}{suffix} [{ref}]")
            block = f"{titles[section]}: " + "; ".join(items)
            if used + len(block) > max_chars:
                break
            lines.append(block)
            used += len(block) + 1
        return "\n".join(lines)


def _line_of(content: str, pos: int) -> int:
    return content.count("\n", 0, pos) + 1


def _run_patterns(
    patterns: list[tuple[str, str, str]], files: list[tuple[str, str]]
) -> list[ArchitectureFinding]:
    findings: list[ArchitectureFinding] = []
    seen: set[tuple[str, str]] = set()
    for path, content in files:
        lowered_path = path.lower()
        for name_filter, pattern, label_template in patterns:
            if name_filter and not re.search(name_filter, lowered_path):
                continue
            for match in re.finditer(pattern, content):
                groups = tuple(g or "" for g in match.groups())
                label = _normalize_label(label_template.format(*groups).strip())
                key = (label.lower(), path)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(
                    ArchitectureFinding(
                        label=label,
                        detail="",
                        source_path=path,
                        line=_line_of(content, match.start()),
                    )
                )
                if len(findings) >= _MAX_FINDINGS_PER_SECTION * 4:
                    break
    return findings[: _MAX_FINDINGS_PER_SECTION * 4]


_HTTP_VERBS = frozenset({"get", "post", "put", "delete", "patch"})


def _normalize_label(label: str) -> str:
    """Render leading HTTP verbs as uppercase regardless of source style."""
    head, sep, tail = label.partition(" ")
    if head.lower() in _HTTP_VERBS:
        return head.upper() + sep + tail
    return label


def _marker_findings(
    files: list[tuple[str, str]], markers: list[tuple[str, str]]
) -> list[ArchitectureFinding]:
    """Match lowercase marker regexes against lowercased content; all
    marker patterns must therefore be written in lowercase."""
    found: dict[str, ArchitectureFinding] = {}
    for path, content in files:
        lowered = content.lower()
        for pattern, label in markers:
            if label in found:
                continue
            match = re.search(pattern, lowered)
            if match:
                found[label] = ArchitectureFinding(
                    label=label,
                    detail="",
                    source_path=path,
                    line=_line_of(content, match.start()),
                )
    return list(found.values())


def _detect_modules(files: list[tuple[str, str]]) -> list[ArchitectureFinding]:
    """Group code files by their closest meaningful package directory.

    Trailing boilerplate segments (src/main/java/...) are stripped from the
    front; deep Java-style packages then collapse naturally because the
    module label is the last one-or-two remaining directory segments.
    """
    module_files: Counter[str] = Counter()
    for path, _content in files:
        normalized = path.replace("\\", "/")
        if not _CODE_EXTENSION_PATTERN.search(normalized):
            continue
        segments = [seg for seg in normalized.split("/") if seg]
        dirs = segments[:-1]
        while dirs and dirs[-1].lower() in _MODULE_STOP_SEGMENTS:
            dirs.pop()
        if not dirs:
            continue
        module = "/".join(dirs[-2:]) if len(dirs) >= 2 else dirs[0]
        module_files[module] += 1
    return [
        ArchitectureFinding(
            label=f"{module}/ ({count} file{'s' if count != 1 else ''})",
            detail="module/package directory",
            source_path=module + "/",
            line=None,
        )
        for module, count in module_files.most_common(_MAX_FINDINGS_PER_SECTION)
    ]


def _detect_config_files(files: list[tuple[str, str]]) -> list[ArchitectureFinding]:
    findings: list[ArchitectureFinding] = []
    seen: set[str] = set()
    for path, _content in sorted(files):
        normalized = path.replace("\\", "/")
        name = normalized.rsplit("/", 1)[-1]
        if name not in _CONFIG_FILE_NAMES or normalized in seen:
            continue
        seen.add(normalized)
        findings.append(
            ArchitectureFinding(label=name, detail="configuration/build file", source_path=path, line=None)
        )
    return findings


def analyze_architecture(files: list[tuple[str, str]]) -> ArchitectureReport:
    """Analyze (file_path, content) pairs and produce an ArchitectureReport.

    Input order is irrelevant: files are sorted internally so identical
    chunk sets always produce byte-identical reports.
    """
    files = sorted(
        ((p, c) for p, c in files if c is not None), key=lambda pair: pair[0]
    )
    sections = {
        "tech_stack": _dedupe(_detect_stack(files)),
        "entry_points": _dedupe(_detect_entry_points(files)),
        "modules": _detect_modules(files),
        "apis": _dedupe(_run_patterns(_API_ROUTE_PATTERNS, files)),
        "services": _detect_services(files),
        "data_storage": _detect_storage(files),
        "integrations": _detect_integrations(files),
        "auth": _marker_findings(files, _AUTH_MARKERS),
        "config_files": _detect_config_files(files),
    }
    capped = {
        section: findings[:_MAX_FINDINGS_PER_SECTION]
        for section, findings in sections.items()
    }
    return ArchitectureReport(sections=capped)


_STORAGE_FILE_MARKERS: list[tuple[str, str]] = [
    (r"schema\.prisma$", "Prisma ORM"),
    (r"(^|/)alembic\.ini$|^migrations/", "Alembic migrations"),
]


def _detect_storage(files: list[tuple[str, str]]) -> list[ArchitectureFinding]:
    findings: dict[str, ArchitectureFinding] = {
        f.label: f for f in _marker_findings(files, _STORAGE_MARKERS)
    }
    for path, _content in files:
        lowered_path = path.lower()
        for pattern, label in _STORAGE_FILE_MARKERS:
            if label in findings:
                continue
            if re.search(pattern, lowered_path):
                findings[label] = ArchitectureFinding(
                    label=label, detail="", source_path=path, line=None
                )
    return list(findings.values())


def _detect_services(files: list[tuple[str, str]]) -> list[ArchitectureFinding]:
    findings: dict[str, ArchitectureFinding] = {}
    annotation_hits = _marker_findings(files, _SERVICE_ANNOTATION_PATTERNS)
    for hit in annotation_hits:
        findings[f"annotation:{hit.label}"] = hit
    seen_names: set[str] = set()
    for path, content in files:
        if not _CODE_EXTENSION_PATTERN.search(path):
            continue
        base = path.replace("\\", "/").rsplit("/", 1)[-1]
        stem = re.sub(r"\.\w+$", "", base)
        if re.search(r"(Service|Repository|UseCase|Interactor|Controller)$", stem):
            key = f"name:{stem}"
            if key not in findings:
                findings[key] = ArchitectureFinding(
                    label=stem, detail="naming convention", source_path=path, line=None
                )
        for match in _SERVICE_NAME_PATTERN.finditer(content):
            name = match.group(1)
            if name in seen_names:
                continue
            seen_names.add(name)
            key = f"type:{name}"
            if key not in findings:
                findings[key] = ArchitectureFinding(
                    label=name,
                    detail="type naming convention",
                    source_path=path,
                    line=_line_of(content, match.start()),
                )
    return list(findings.values())


def _detect_integrations(files: list[tuple[str, str]]) -> list[ArchitectureFinding]:
    findings: dict[str, ArchitectureFinding] = {}

    def add(finding: ArchitectureFinding) -> None:
        findings.setdefault(f"integration:{finding.label}", finding)

    hosts: Counter[str] = Counter()
    host_example: dict[str, tuple[str, int]] = {}
    for path, content in files:
        for match in _URL_PATTERN.finditer(content):
            host = match.group(1).lower()
            if host in _IGNORED_URL_HOSTS or host.startswith("schema"):
                continue
            hosts[host] += 1
            host_example.setdefault(host, (path, _line_of(content, match.start())))
    for host, _count in hosts.most_common(_MAX_FINDINGS_PER_SECTION):
        path, line = host_example[host]
        add(ArchitectureFinding(label=host, detail="external URL host", source_path=path, line=line))

    for finding in _marker_findings(files, _INTEGRATION_SDK_MARKERS):
        add(finding)
    return list(findings.values())


def _dedupe(findings: list[ArchitectureFinding]) -> list[ArchitectureFinding]:
    seen: set[tuple[str, str]] = set()
    unique: list[ArchitectureFinding] = []
    for finding in findings:
        key = (finding.label.lower(), finding.source_path)
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    return unique
