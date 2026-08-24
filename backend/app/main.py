"""Nexus Dev AI - FastAPI entry point.

Creates the app, configures CORS, registers API routers and exposes
health endpoints.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes.chat import router as chat_router
from app.api.routes.repositories import router as repositories_router
from app.core.config import settings
from app.core.database import init_db
from app.core.logging import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)

app = FastAPI(
    title="Nexus Dev AI",
    description="AI Software Engineering Assistant",
    version="0.1.0",
)


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("Database unavailable: %s", exc.__class__.__name__)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled application error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=[
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
    ],
    allow_headers=[
        "Authorization",
        "Content-Type",
    ],
)

app.include_router(chat_router)
app.include_router(repositories_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"name": "Nexus Dev AI", "status": "ok", "version": "0.1.0"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.on_event("startup")
def on_startup() -> None:
    logger.info(
        "Nexus Dev AI starting (llm=%s, embeddings=%s)",
        settings.llm_provider,
        settings.embedding_provider,
    )
    try:
        init_db()
    except Exception as exc:
        logger.error("Database initialization failed: %s", exc)
        logger.error(
            "Start the database first, e.g.: docker compose up -d postgres"
        )
