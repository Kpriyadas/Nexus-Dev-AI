"""Hybrid retrieval over stored code chunks.

Stage 1 (SQL): fetch the top RETRIEVAL_CANDIDATES vector candidates via
pgvector cosine distance.
Stage 2 (Python): re-rank candidates by combining
  - normalized semantic similarity   (weight 0.55)
  - quadratic keyword coverage of the question tokens in chunk content
    (weight 0.30)
  - question-token hits in file_path (weight 0.15)
plus a structural SOURCE_BONUS for clean src/lib production paths and minus
a small noise penalty for generated/test/config/resource files, so real
source code wins for architecture and data-flow questions even when mock
embeddings produce flat lexical similarities.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import CodeChunk
from app.rag.embedder import Embedder

SEMANTIC_WEIGHT = 0.55
KEYWORD_WEIGHT = 0.30
PATH_WEIGHT = 0.15
NOISE_PENALTY = 0.10
# Applied on top of NOISE_PENALTY when a noise-path file also shares no
# relevant tokens with the question (pure boilerplate).
NOISE_IRRELEVANT_EXTRA_PENALTY = 0.10
# Structural prior for clean production source trees (src/lib), mirroring the
# noise penalty so real code outranks config/resource files even when the
# question shares no literal tokens with the code.
SOURCE_BONUS = 0.20

_TOKEN_PATTERN = re.compile(r"[a-z0-9_]+")

# Conversational filler that must not drive keyword matching.
_STOPWORDS = frozenset(
    """explain describe what where how why which when who whom whose the this
    that these those a an of in on for to is are was were be been being does do
    did and or but if then else show give tell find list want understand about
    project repository repo code file files please me my our your""".split()
)

# Generated/test/config/resource paths that rarely answer architecture or
# data-flow questions.
_NOISE_PATH_PATTERN = re.compile(
    r"(^|/)(res|androidTest|test|tests|generated|build)(/|$)"
    r"|\.(gradle|kts|toml|properties)$"
    r"|(^|/)(themes?|colors?|strings)\.xml$"
    r"|(^|/)AndroidManifest\.xml$",
    re.IGNORECASE,
)

# Production source trees; never noise-flagged paths.
_SOURCE_PATH_PATTERN = re.compile(r"(^|/)(src|lib)(/|$)", re.IGNORECASE)


@dataclass(frozen=True)
class RetrievedChunk:
    content: str
    file_path: str
    start_line: int
    end_line: int
    score: float


@dataclass(frozen=True)
class _Candidate:
    content: str
    file_path: str
    start_line: int
    end_line: int
    similarity: float


def question_tokens(question: str) -> list[str]:
    """Lowercase alphanumeric tokens minus stopwords; min length 3."""
    return [
        token
        for token in _TOKEN_PATTERN.findall(question.lower())
        if len(token) >= 3 and token not in _STOPWORDS
    ]


def _minmax(values: list[float]) -> list[float]:
    if not values:
        return []
    low, high = min(values), max(values)
    if high == low:
        return [1.0 if high > 0 else 0.0] * len(values)
    return [(v - low) / (high - low) for v in values]


def _scale_by_max(values: list[float]) -> list[float]:
    """Normalize to [0, 1] by dividing by the maximum value.

    Unlike min-max this preserves relative magnitude instead of stretching
    tiny mock-vector differences across the full range.
    """
    if not values:
        return []
    peak = max(values)
    if peak <= 0:
        return [0.0] * len(values)
    return [v / peak for v in values]


def _is_noise_path(file_path: str) -> bool:
    return bool(_NOISE_PATH_PATTERN.search(file_path))


def _keyword_scores(kw_hits: list[int], token_count: int) -> list[float]:
    """Quadratic token-coverage: matching every question token earns full
    credit; a single common-token accident ("data" in an XML rules file)
    earns a quarter of it."""
    if token_count == 0 or not kw_hits:
        return [0.0] * len(kw_hits)
    return [min(1.0, hits / token_count) ** 2 for hits in kw_hits]


def rerank(candidates: list[_Candidate], question: str) -> list[RetrievedChunk]:
    """Score candidates with semantic + keyword + path signals."""
    tokens = question_tokens(question)

    sims = [c.similarity for c in candidates]
    kw_hits = [
        sum(1 for t in tokens if t in c.content.lower()) for c in candidates
    ]
    path_flags = [_is_noise_path(c.file_path) for c in candidates]
    # Path-token credit is only meaningful for real source files; generated
    # or resource filenames ("data_extraction_rules.xml") would otherwise
    # farm false bonuses from words like "data".
    path_hits = [
        0.0
        if flag
        else float(sum(2 for t in tokens if t in c.file_path.lower()))
        for c, flag in zip(candidates, path_flags)
    ]

    sims_norm = _scale_by_max(sims)
    kw_norm = _keyword_scores(kw_hits, len(tokens))
    path_norm = _minmax(path_hits)

    scored: list[RetrievedChunk] = []
    for candidate, s, k, p, kw_raw, flag in zip(
        candidates, sims_norm, kw_norm, path_norm, kw_hits, path_flags
    ):
        penalty = 0.0
        if flag:
            penalty = NOISE_PENALTY
            if kw_raw == 0 and p == 0:
                penalty += NOISE_IRRELEVANT_EXTRA_PENALTY
        bonus = 0.0
        if not flag and _SOURCE_PATH_PATTERN.search(candidate.file_path):
            bonus = SOURCE_BONUS
        score = (
            SEMANTIC_WEIGHT * s
            + KEYWORD_WEIGHT * k
            + PATH_WEIGHT * p
            - penalty
            + bonus
        )
        scored.append(
            RetrievedChunk(
                content=candidate.content,
                file_path=candidate.file_path,
                start_line=candidate.start_line,
                end_line=candidate.end_line,
                score=round(score, 4),
            )
        )

    scored.sort(key=lambda chunk: chunk.score, reverse=True)
    return [chunk for chunk in scored if chunk.score > 0]


class Retriever:
    def __init__(self, embedder: Embedder | None = None) -> None:
        self._embedder = embedder or Embedder()

    def retrieve(
        self, session: Session, question: str, repository_id: uuid.UUID, top_k: int
    ) -> list[RetrievedChunk]:
        """Fetch vector candidates, then hybrid-rank them."""
        query_vector = self._embedder.embed_texts([question])[0]

        rows = session.execute(
            select(
                CodeChunk.content,
                CodeChunk.file_path,
                CodeChunk.start_line,
                CodeChunk.end_line,
                CodeChunk.embedding.cosine_distance(query_vector).label("distance"),
            )
            .where(CodeChunk.repository_id == repository_id)
            .order_by("distance")
            .limit(settings.retrieval_candidates)
        ).all()

        candidates = [
            _Candidate(
                content=row.content,
                file_path=row.file_path,
                start_line=row.start_line,
                end_line=row.end_line,
                similarity=round(1.0 - row.distance, 4),
            )
            for row in rows
            if row.distance < 1.0
        ]
        ranked = rerank(candidates, question)
        return ranked[:top_k]
