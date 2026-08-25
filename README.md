# Nexus Dev AI

AI-powered software engineering assistant that understands a project's codebase and answers developer questions using Retrieval-Augmented Generation (RAG).

## Stack

- **Frontend**: React + TypeScript + Vite
- **Backend**: Python + FastAPI
- **AI**: OpenAI Responses API + Embeddings, provider-agnostic LLM service
- **Data**: PostgreSQL + pgvector

## Quick start

### 1. Database

```bash
docker compose up -d
```

### 2. Backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate          # Windows (source venv/bin/activate on Unix)
pip install -r requirements.txt
copy .env.example .env         # then edit .env (set OPENAI_API_KEY, LLM_PROVIDER)
python -m uvicorn app.main:app --reload
```

Swagger: http://127.0.0.1:8000/docs

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

App: http://localhost:5173

## Usage flow

1. Connect a repository (local path) in the UI.
2. Click **Ingest repository** — files are discovered, chunked, embedded and stored in pgvector.
3. Ask questions like *"Where is authentication implemented?"* — answers include source references (file + line ranges).

## Tests

```bash
cd backend
python -m tests.test_ingestion
# or: python -m pytest tests/
```

## Configuration

See `backend/.env.example`. Never commit `backend/.env`. The OpenAI API key stays on the backend only; the browser never receives it.
