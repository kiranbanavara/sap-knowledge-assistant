# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Install (editable, Python ≥3.11). The base package has **no vector store backend** — pick an extra:
```bash
pip install -e ".[dev]"          # dev tools (pulls in the chroma backend for tests)
pip install -e ".[chroma]"       # local ChromaDB backend
pip install -e ".[hana]"         # SAP HANA Cloud backend (slim install for BTP)
```

Run the API (serves FastAPI + the static `frontend/` at `/`):
```bash
uvicorn src.api.main:app --reload
```

Ingest documents via the Typer CLI:
```bash
python scripts/ingest.py file <path>             # one file
python scripts/ingest.py dir  <path> --area procure-to-pay
python scripts/ingest.py status                  # chunks indexed
python scripts/ingest.py reset                   # drop the collection
```

Tests (pytest, `asyncio_mode = auto`, testpaths=`tests`):
```bash
pytest                                           # full suite
pytest tests/test_api.py                         # one file
pytest tests/test_api.py::TestChatEndpoint::test_basic_question
pytest -k ingest                                 # by keyword
```

Docker:
```bash
docker compose up --build                        # API on :8000, open-webui on :3000
```

## Architecture

RAG over SAP documentation. Three layers behind one FastAPI app; the key design decision is a **vector store abstraction that lets ChromaDB (demo/local) and SAP HANA Vector (BTP production) be swapped by changing `VECTOR_STORE` in `.env` — no code changes**.

**Request flow** (`POST /chat` in `src/api/main.py`):
`KnowledgeAssistant.ask()` (`src/assistant/chain.py`) →
`get_vector_store().similarity_search()` with optional `process_area` / `language` metadata filters →
`format_context()` + `RAG_PROMPT_TEMPLATE` (`src/assistant/prompts.py`) →
Anthropic `messages.create` (or `messages.stream` for SSE via `/chat` with `stream: true`) →
`AssistantResponse(answer, sources, tokens_used)`.

**Ingestion flow** (`scripts/ingest.py` CLI or `POST /ingest`):
`load_file` / `load_directory` (`src/ingestion/loaders.py`) dispatches by suffix to PDF/DOCX/HTML/TXT/MD loaders → returns `{content, source, page?, detected_language}` dicts →
`chunk_pages` (`src/ingestion/chunker.py`) two-pass splits (Markdown headers first, then `RecursiveCharacterTextSplitter` for oversized sections; plain text skips the first pass) →
`detect_process_area` tags each chunk by keyword frequency across `PROCESS_AREA_KEYWORDS` (en+de) unless caller supplies an override →
`store.add_documents` embeds with OpenAI `text-embedding-3-small` and writes to the active store.

**Vector store contract** (`src/vectorstore/base.py`): any new backend subclasses `VectorStoreBase` (`add_documents`, `similarity_search` with `process_area`/`language` filters, `delete_collection`, `count`) and returns `SearchResult` dataclasses. `get_vector_store()` in `src/vectorstore/__init__.py` is the only dispatch point — it reads `settings.vector_store` and returns `ChromaVectorStore` or `HanaVectorStore`. Both stores apply `settings.retrieval_score_threshold` to filter low-relevance hits before returning.

**Config** (`src/config.py`): a single `pydantic-settings` `Settings` object loaded from `.env`. All other modules read `from src.config import settings` — do not read env vars directly. LLM = Anthropic (default `claude-haiku-4-5-20251001`); embeddings = OpenAI (separate key). `cors_origins` is fixed to localhost ports 3000/5173.

**Frontend**: static `frontend/` (plain HTML/CSS/JS, no build step) mounted at `/` by `app.mount(...)` at the bottom of `src/api/main.py` — note this mount swallows any route added *after* it, so new API routes must be declared above the `app.mount` call.

## Conventions worth knowing

- Metadata schema passed through the whole pipeline: `{source, page, process_area, language}`. Adding a new filter means touching all four: loader → chunker → both stores' `similarity_search` → optional API request field.
- `process_area` values in use: `procure-to-pay`, `order-to-cash`, `finance`, `inventory`, `hr`, `general`. Extend `PROCESS_AREA_KEYWORDS` in `chunker.py` to add more (supply both English and German keywords).
- Language detection is a crude word-overlap heuristic for en/de only (`_detect_language` in `loaders.py`). Not a general-purpose detector.
- Tests mock the assistant and vector store — they do NOT require API keys or network. `tests/test_api.py` monkey-patches `api_module.assistant` directly; follow that pattern.
- The `SYSTEM_PROMPT` requires grounded, cited answers and refuses to use model-internal SAP knowledge. When changing retrieval or prompts, preserve this behavior or update the prompt explicitly.
