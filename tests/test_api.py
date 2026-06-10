"""
API tests using FastAPI TestClient.
These mock the assistant and vector store — no API keys needed.
"""

import pytest
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient


@pytest.fixture
def mock_assistant():
    from src.assistant.chain import AssistantResponse
    from src.vectorstore.base import SearchResult

    mock = MagicMock()
    mock.ask.return_value = AssistantResponse(
        answer="To create a purchase requisition, use transaction ME51N.",
        sources=[
            SearchResult(
                content="Create a Purchase Requisition using ME51N.",
                source="purchase_requisition_guide.md",
                process_area="procure-to-pay",
                language="en",
                score=0.91,
                page=1,
            )
        ],
        tokens_used=320,
    )
    return mock


@pytest.fixture
def client(mock_assistant):
    from src.api import main as api_module
    from src.api.main import app

    original = api_module.assistant
    api_module.assistant = mock_assistant

    with patch("src.api.main.get_vector_store") as mock_store:
        mock_store.return_value.count.return_value = 42
        yield TestClient(app)

    api_module.assistant = original


class TestChatEndpoint:

    def test_basic_question(self, client, mock_assistant):
        response = client.post("/chat", json={"question": "How do I create a PR?"})
        assert response.status_code == 200
        body = response.json()
        assert "answer" in body
        assert "ME51N" in body["answer"]
        assert len(body["sources"]) == 1
        assert body["sources"][0]["source"] == "purchase_requisition_guide.md"

    def test_with_process_area_filter(self, client, mock_assistant):
        client.post("/chat", json={
            "question": "How do I post a GR?",
            "process_area": "procure-to-pay",
            "language": "en",
        })
        mock_assistant.ask.assert_called_once_with(
            question="How do I post a GR?",
            process_area="procure-to-pay",
            language="en",
        )

    def test_empty_question_returns_422(self, client):
        response = client.post("/chat", json={})
        assert response.status_code == 422


class TestHealthEndpoint:

    def test_health_returns_ok(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["chunks_indexed"] == 42


class TestIngestEndpoint:

    def test_ingest_text_file(self, client):
        with patch("src.api.main.ingest_bytes") as mock_ingest:
            mock_ingest.return_value = {
                "files_processed": 1,
                "chunks_stored": 14,
                "source": "test_guide.txt",
            }
            content = b"How to create a purchase order in SAP using ME21N."
            response = client.post(
                "/ingest",
                files={"file": ("test_guide.txt", content, "text/plain")},
            )
            assert response.status_code == 200
            assert response.json()["chunks_stored"] == 14

    def test_ingest_unsupported_type_returns_400(self, client):
        with patch("src.api.main.ingest_bytes", side_effect=ValueError("Unsupported file type: .xlsx")):
            response = client.post(
                "/ingest",
                files={"file": ("data.xlsx", b"fake", "application/vnd.ms-excel")},
            )
            assert response.status_code == 400


class TestChromaFilterBuilding:
    """Chroma requires multi-key where clauses to be wrapped in $and."""

    def _make_store(self):
        with patch("src.vectorstore.chroma_store.OpenAIEmbeddings"), \
             patch("chromadb.PersistentClient"), \
             patch("langchain_chroma.Chroma") as mock_chroma:
            from src.vectorstore.chroma_store import ChromaVectorStore
            store = ChromaVectorStore()
            store._store.similarity_search_with_relevance_scores.return_value = []
            return store

    def test_no_filters_passes_none(self):
        store = self._make_store()
        store.similarity_search("q")
        _, kwargs = store._store.similarity_search_with_relevance_scores.call_args
        assert kwargs["filter"] is None

    def test_single_filter_passes_flat_dict(self):
        store = self._make_store()
        store.similarity_search("q", process_area="finance")
        _, kwargs = store._store.similarity_search_with_relevance_scores.call_args
        assert kwargs["filter"] == {"process_area": {"$eq": "finance"}}

    def test_both_filters_wrapped_in_and(self):
        store = self._make_store()
        store.similarity_search("q", process_area="procure-to-pay", language="en")
        _, kwargs = store._store.similarity_search_with_relevance_scores.call_args
        assert kwargs["filter"] == {
            "$and": [
                {"process_area": {"$eq": "procure-to-pay"}},
                {"language": {"$eq": "en"}},
            ]
        }


class TestApiKeyAuth:
    """When settings.api_key is set, /chat and /ingest require X-API-Key.
    /health must stay open — the CF health check probes it unauthenticated."""

    @pytest.fixture
    def locked_client(self, client, monkeypatch):
        from src.config import settings
        monkeypatch.setattr(settings, "api_key", "test-secret")
        return client

    def test_chat_without_key_rejected(self, locked_client):
        response = locked_client.post("/chat", json={"question": "hi"})
        assert response.status_code == 401

    def test_chat_with_wrong_key_rejected(self, locked_client):
        response = locked_client.post(
            "/chat", json={"question": "hi"}, headers={"X-API-Key": "wrong"}
        )
        assert response.status_code == 401

    def test_chat_with_correct_key_allowed(self, locked_client):
        response = locked_client.post(
            "/chat", json={"question": "hi"}, headers={"X-API-Key": "test-secret"}
        )
        assert response.status_code == 200

    def test_ingest_without_key_rejected(self, locked_client):
        response = locked_client.post(
            "/ingest", files={"file": ("t.txt", b"hello", "text/plain")}
        )
        assert response.status_code == 401

    def test_health_stays_open(self, locked_client):
        response = locked_client.get("/health")
        assert response.status_code == 200

    def test_empty_api_key_disables_auth(self, client):
        response = client.post("/chat", json={"question": "hi"})
        assert response.status_code == 200


class TestDocumentEndpoints:
    """GET /documents aggregates sources; DELETE removes one source's chunks."""

    def test_list_documents(self, client):
        with patch("src.api.main.get_vector_store") as gs:
            gs.return_value.list_sources.return_value = [
                {"source": "a.md", "process_area": "finance", "language": "en", "chunks": 3},
                {"source": "b.pdf", "process_area": "hr", "language": "de", "chunks": 5},
            ]
            response = client.get("/documents")
        assert response.status_code == 200
        body = response.json()
        assert len(body["documents"]) == 2
        assert body["total_chunks"] == 8
        assert body["documents"][0]["source"] == "a.md"

    def test_delete_document(self, client):
        with patch("src.api.main.get_vector_store") as gs:
            gs.return_value.delete_by_source.return_value = 5
            response = client.delete("/documents/a.md")
        assert response.status_code == 200
        assert response.json() == {"source": "a.md", "deleted_chunks": 5}
        gs.return_value.delete_by_source.assert_called_once_with("a.md")

    def test_delete_unknown_document_404(self, client):
        with patch("src.api.main.get_vector_store") as gs:
            gs.return_value.delete_by_source.return_value = 0
            response = client.delete("/documents/nope.md")
        assert response.status_code == 404

    def test_documents_require_api_key_when_set(self, client, monkeypatch):
        from src.config import settings
        monkeypatch.setattr(settings, "api_key", "test-secret")
        assert client.get("/documents").status_code == 401
        assert client.delete("/documents/a.md").status_code == 401
