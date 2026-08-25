"""Flow service: builds the deterministic flow graph for a repository
from its stored code chunks (no LLM, no filesystem access).

The rendered summary feeds data/API flow questions ("Explain the login
flow", "How does this API work end-to-end?") through the normal chat/RAG
flow with honest file:line references.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.rag.flow import FlowGraph, build_flow_graph
from app.services.architecture_service import load_repository_files


class FlowService:
    def build_graph(self, session: Session, repository_id: uuid.UUID) -> FlowGraph:
        return build_flow_graph(load_repository_files(session, repository_id))
