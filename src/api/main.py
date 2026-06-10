"""
FastAPI app — three endpoints:

  POST /chat       — ask a question, get an answer + sources
  POST /ingest     — upload a document to the knowledge base
  GET  /health     — liveness + chunk count
"""

import json
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Depends, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security.api_key import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from src.config import settings
from src.assistant.chain import KnowledgeAssistant
from src.ingestion.pipeline import ingest_bytes
from src.vectorstore import get_vector_store

app = FastAPI(
    title="SAP Knowledge Assistant",
    description="AI-powered SAP documentation assistant — ChromaDB / HANA Vector",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

assistant = KnowledgeAssistant()

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(api_key: str | None = Security(_api_key_header)):
    """Guards /chat and /ingest. No-op when settings.api_key is unset.
    /health stays open — the CF health check depends on it."""
    if settings.api_key and api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ── Request / Response models ──────────────────────────────────────────────

class ChatRequest(BaseModel):
    question: str
    process_area: str | None = None
    language: str | None = None
    stream: bool = False


class ChatResponse(BaseModel):
    answer: str
    sources: list[dict]
    tokens_used: int


class IngestResponse(BaseModel):
    files_processed: int
    chunks_stored: int
    source: str
    replaced_chunks: int = 0


class DocumentInfo(BaseModel):
    source: str
    process_area: str
    language: str
    chunks: int


class DocumentListResponse(BaseModel):
    documents: list[DocumentInfo]
    total_chunks: int


class DocumentDeleteResponse(BaseModel):
    source: str
    deleted_chunks: int


class HealthResponse(BaseModel):
    status: str
    vector_store: str
    chunks_indexed: int


# ── Endpoints ──────────────────────────────────────────────────────────────

@app.post("/chat", response_model=ChatResponse, dependencies=[Depends(require_api_key)])
async def chat(request: ChatRequest):
    """
    Ask a question against the SAP knowledge base.

    Optionally filter by process_area (e.g. 'procure-to-pay')
    or language ('en' | 'de') to improve retrieval precision.
    """
    if request.stream:
        return _stream_response(request)

    try:
        result = assistant.ask(
            question=request.question,
            process_area=request.process_area,
            language=request.language,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return ChatResponse(
        answer=result.answer,
        sources=[
            {
                "source": s.source,
                "page": s.page,
                "process_area": s.process_area,
                "score": round(s.score, 3),
            }
            for s in result.sources
        ],
        tokens_used=result.tokens_used,
    )


def _stream_response(request: ChatRequest):
    """Server-sent events stream for real-time chat UI."""

    def generate():
        for chunk in assistant.ask_stream(
            question=request.question,
            process_area=request.process_area,
            language=request.language,
        ):
            if isinstance(chunk, str):
                yield f"data: {json.dumps({'type': 'text', 'content': chunk})}\n\n"
            elif isinstance(chunk, dict):
                yield f"data: {json.dumps({'type': 'done', **chunk})}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.post("/ingest", response_model=IngestResponse, dependencies=[Depends(require_api_key)])
async def ingest(
    file: UploadFile = File(...),
    process_area: str | None = Form(default=None),
):
    """
    Upload a document (PDF, DOCX, HTML, TXT) to the knowledge base.

    process_area: optional hint — if omitted, auto-detected from content.
    Supported values: procure-to-pay, order-to-cash, finance, inventory, hr, general
    """
    content = await file.read()
    filename = file.filename or "upload"

    # Replace semantics: re-uploading a file must not duplicate its chunks.
    try:
        replaced = int(get_vector_store().delete_by_source(filename))
    except Exception:
        replaced = 0

    try:
        result = ingest_bytes(
            file_bytes=content,
            filename=filename,
            process_area=process_area,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return IngestResponse(
        files_processed=result["files_processed"],
        chunks_stored=result["chunks_stored"],
        source=result.get("source", filename),
        replaced_chunks=replaced,
    )


@app.get("/documents", response_model=DocumentListResponse, dependencies=[Depends(require_api_key)])
async def list_documents():
    """List ingested source documents, aggregated from chunk metadata."""
    try:
        docs = get_vector_store().list_sources()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return DocumentListResponse(
        documents=[DocumentInfo(**d) for d in docs],
        total_chunks=sum(d["chunks"] for d in docs),
    )


@app.delete("/documents/{source}", response_model=DocumentDeleteResponse, dependencies=[Depends(require_api_key)])
async def delete_document(source: str):
    """Remove every chunk belonging to one source document."""
    try:
        deleted = int(get_vector_store().delete_by_source(source))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if deleted == 0:
        raise HTTPException(status_code=404, detail=f"No chunks found for source '{source}'")

    return DocumentDeleteResponse(source=source, deleted_chunks=deleted)


@app.get("/health", response_model=HealthResponse)
async def health():
    """Liveness check — also reports how many chunks are indexed."""
    try:
        store = get_vector_store()
        count = store.count()
    except Exception:
        count = -1

    return HealthResponse(
        status="ok",
        vector_store=settings.vector_store,
        chunks_indexed=count,
    )


app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")

# ── Entry point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "src.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=True,
    )
