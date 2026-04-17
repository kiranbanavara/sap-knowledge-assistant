"""
SAP HANA Vector Store — production swap for ChromaDB.

Install extra deps:  pip install ".[hana]"
Set in .env:         vector_store=hana

Nothing else in the codebase changes. This is the 2-line swap:
  .env:  vector_store=hana (instead of chroma)
  That's it. The factory in __init__.py handles the rest.
"""

from langchain_openai import OpenAIEmbeddings

from src.config import settings
from src.vectorstore.base import VectorStoreBase, SearchResult


class HanaVectorStore(VectorStoreBase):
    """
    SAP HANA Cloud Vector Engine implementation.
    Requires hdbcli and langchain-hana packages.
    """

    def __init__(self):
        try:
            from hdbcli import dbapi
            from langchain_hana import HanaDB
        except ImportError:
            raise RuntimeError(
                "SAP HANA dependencies not installed. Run: pip install '.[hana]'"
            )

        self._embeddings = OpenAIEmbeddings(
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            api_key=settings.openai_api_key,
        )

        conn = dbapi.connect(
            address=settings.hana_host,
            port=settings.hana_port,
            user=settings.hana_user,
            password=settings.hana_password,
            encrypt=True,
        )

        self._store = HanaDB(
            connection=conn,
            embedding=self._embeddings,
            table_name=settings.hana_table,
        )

    def add_documents(self, docs: list[dict]) -> int:
        from langchain_core.documents import Document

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
        filter_dict: dict = {}
        if process_area:
            filter_dict["process_area"] = process_area
        if language:
            filter_dict["language"] = language

        results = self._store.similarity_search_with_score(
            query,
            k=k,
            filter=filter_dict if filter_dict else None,
        )

        return [
            SearchResult(
                content=doc.page_content,
                source=doc.metadata.get("source", ""),
                process_area=doc.metadata.get("process_area", "general"),
                language=doc.metadata.get("language", "en"),
                score=float(score),
                page=doc.metadata.get("page"),
            )
            for doc, score in results
            if float(score) >= settings.retrieval_score_threshold
        ]

    def delete_collection(self) -> None:
        self._store.delete(filter={})

    def delete_by_source(self, source: str) -> int:
        """Delete every chunk whose metadata.source matches `source`."""
        try:
            before = self.count()
            self._store.delete(filter={"source": source})
            after = self.count()
        except Exception:
            return 0
        return max(0, before - after)

    def count(self) -> int:
        return len(self._store.get()["ids"])
