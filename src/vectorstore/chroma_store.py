from langchain_openai import OpenAIEmbeddings
from langchain_core.documents import Document

from src.config import settings
from src.vectorstore.base import VectorStoreBase, SearchResult


class ChromaVectorStore(VectorStoreBase):
    """
    ChromaDB-backed vector store. Persists to disk — survives restarts.

    Swap to SAP HANA: set vector_store=hana in .env and use HanaVectorStore.
    The interface (add_documents, similarity_search, etc.) is identical.
    """

    def __init__(self):
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
            from langchain_chroma import Chroma
        except ImportError:
            raise RuntimeError(
                "ChromaDB dependencies not installed. Run: pip install '.[chroma]'"
            )

        self._embeddings = OpenAIEmbeddings(
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            api_key=settings.openai_api_key,
        )
        self._client = chromadb.PersistentClient(
            path=settings.chroma_persist_dir,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._store = Chroma(
            client=self._client,
            collection_name=settings.chroma_collection,
            embedding_function=self._embeddings,
        )

    def add_documents(self, docs: list[dict]) -> int:
        """
        docs: list of {content, source, process_area, language, page?}
        """
        lc_docs = [
            Document(
                page_content=d["content"],
                metadata={
                    "source": d.get("source", "unknown"),
                    "process_area": d.get("process_area", "general"),
                    "language": d.get("language", "en"),
                    "page": d.get("page"),
                },
            )
            for d in docs
        ]
        self._store.add_documents(lc_docs)
        return len(lc_docs)

    def similarity_search(
        self,
        query: str,
        k: int = 6,
        process_area: str | None = None,
        language: str | None = None,
    ) -> list[SearchResult]:
        conditions: list[dict] = []
        if process_area:
            conditions.append({"process_area": {"$eq": process_area}})
        if language:
            conditions.append({"language": {"$eq": language}})

        if not conditions:
            where = None
        elif len(conditions) == 1:
            where = conditions[0]
        else:
            where = {"$and": conditions}

        results = self._store.similarity_search_with_relevance_scores(
            query,
            k=k,
            filter=where,
        )

        return [
            SearchResult(
                content=doc.page_content,
                source=doc.metadata.get("source", ""),
                process_area=doc.metadata.get("process_area", "general"),
                language=doc.metadata.get("language", "en"),
                score=score,
                page=doc.metadata.get("page"),
            )
            for doc, score in results
            if score >= settings.retrieval_score_threshold
        ]

    def delete_collection(self) -> None:
        self._client.delete_collection(settings.chroma_collection)

    def delete_by_source(self, source: str) -> int:
        """
        Remove every chunk whose metadata.source matches `source`.

        Goes through the raw chromadb Collection so we can both fetch
        matching IDs (for an accurate count) and delete by ID — the
        langchain-chroma wrapper's `delete()` does not accept a `where`
        filter.
        """
        try:
            col = self._client.get_collection(settings.chroma_collection)
        except Exception:
            return 0

        result = col.get(where={"source": source})
        ids = result.get("ids", []) if result else []
        if not ids:
            return 0
        col.delete(ids=ids)
        return len(ids)

    def count(self) -> int:
        col = self._client.get_collection(settings.chroma_collection)
        return col.count()

    def list_sources(self) -> list[dict]:
        try:
            col = self._client.get_collection(settings.chroma_collection)
        except Exception:
            return []

        result = col.get(include=["metadatas"])
        aggregated: dict[str, dict] = {}
        for md in result.get("metadatas") or []:
            md = md or {}
            src = md.get("source", "unknown")
            entry = aggregated.setdefault(src, {
                "source": src,
                "process_area": md.get("process_area", "general"),
                "language": md.get("language", "en"),
                "chunks": 0,
            })
            entry["chunks"] += 1
        return sorted(aggregated.values(), key=lambda e: e["source"])
