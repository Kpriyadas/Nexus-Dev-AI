# Nexus Dev AI - Architecture

## High-Level Architecture

```text
                         NEXUS DEV AI
                              |
                    +---------+---------+
                    |                   |
                    v                   v
                React UI           Project Upload
                    |                   |
                    |                   v
                    |             Ingestion Service
                    |                   |
                    |            File Discovery
                    |            File Reading
                    |              Chunking
                    |             Embeddings
                    |                   v
                    |            PostgreSQL +
                    |               pgvector
                    |                   |
                    +---------+---------+
                              |
                              v
                        FastAPI Backend
                              |
                         Chat Route
                              |
                        Chat Service
                              |
                        Retrieval Service
                              |
                     Semantic Similarity Search
                              |
                     Relevant Code Chunks
                              |
                      Prompt Construction
                              |
                        LLM Service
                              |
                    +---------+---------+
                    |                   |
                    v                   v
              OpenAI Provider    Local/Mock Provider
```

## Layers

| Layer | Responsibility | Location |
|---|---|---|
| API | HTTP endpoints, request/response handling | `app/api/routes/` |
| Schema | Request/response contracts (Pydantic) | `app/schemas/` |
| Service | Business logic | `app/services/` |
| RAG | Chunking, embedding, retrieval | `app/rag/` |
| Data | PostgreSQL + pgvector persistence | `app/models/`, `app/core/database.py` |

## Request Flow

```text
React
  | POST /api/chat
  v
FastAPI -> Chat Route -> Chat Service
  -> Retrieval Service (question embedding + vector search)
  -> Top-K chunks -> Prompt Builder -> LLM Service
  -> Provider (OpenAI / Mock)
  -> Answer + Sources -> React
```

## LLM Provider Abstraction

`LLMProvider` is an abstract base class with a single `generate()`
method. `OpenAIProvider` uses the OpenAI Responses API; `MockProvider`
returns deterministic local responses for development and tests. The
provider is selected via the `LLM_PROVIDER` environment variable.

## Data Model

```text
repositories
--------------------------------
id (uuid)
name
path
status
created_at

code_chunks
--------------------------------
id (uuid)
repository_id -> repositories.id
file_path
content
start_line
end_line
language
embedding vector(1536)
created_at
```

## Security Principles

- Secrets live only in `backend/.env`; never committed, never sent to React.
- Repository content is untrusted data: the prompt explicitly treats it as context, not instructions.
- The system reads code; it never executes code.
- Errors returned to clients never include internal stack traces.

## Development

- Backend: `cd backend && python -m uvicorn app.main:app --reload`
- Swagger: http://127.0.0.1:8000/docs
- Frontend: `cd frontend && npm run dev` -> http://localhost:5173
- Database: `docker compose up -d`
