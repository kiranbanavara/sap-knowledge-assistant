"""
SAP HANA Vector Store — production swap for ChromaDB.

Install extra deps:  pip install ".[hana]"
Set in .env:         vector_store=hana

Nothing else in the codebase changes. This is the 2-line swap:
  .env:  vector_store=hana (instead of chroma)
  That's it. The factory in __init__.py handles the rest.

Notes on langchain-hana semantics (verified against HANA Cloud free tier):
  - similarity_search_with_score returns COSINE_SIMILARITY (higher = better,
    ordered DESC), so the same `score >= threshold` filter as the Chroma
    path applies.
  - HanaDB has no `get()`; counting goes through SQL on the table directly.
  - delete(filter={}) is the documented "delete all rows" call.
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

        self._dbapi = dbapi
        self._embeddings = OpenAIEmbeddings(
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            api_key=settings.openai_api_key,
        )

        self._conn = self._connect()
        self._store = HanaDB(
            connection=self._conn,
            embedding=self._embeddings,
            table_name=settings.hana_table,
        )

    def _connect(self):
        return self._dbapi.connect(
            address=settings.hana_host,
            port=settings.hana_port,
            user=settings.hana_user,
            password=settings.hana_password,
            encrypt=True,
        )

    def _ensure_connection(self) -> None:
        # The HANA Cloud free tier auto-stops nightly; a long-running app
        # holds a dead socket after the instance comes back.
        if not self._conn.isconnected():
            self._conn = self._connect()
            self._store.connection = self._conn

    def add_documents(self, docs: list[dict]) -> int:
        from langchain_core.documents import Document

        self._ensure_connection()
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

        self._ensure_connection()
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
        self._ensure_connection()
        self._store.delete(filter={})

    def delete_by_source(self, source: str) -> int:
        """Delete every chunk whose metadata.source matches `source`."""
        from langchain_hana.vectorstores.create_where_clause import CreateWhereClause

        self._ensure_connection()
        where_clause, params = CreateWhereClause(self._store)({"source": source})
        matching = self._sql_scalar(
            f'SELECT COUNT(*) FROM "{self._store.table_name}" {where_clause}', params
        )
        if matching:
            self._store.delete(filter={"source": source})
        return matching

    def count(self) -> int:
        self._ensure_connection()
        return self._sql_scalar(f'SELECT COUNT(*) FROM "{self._store.table_name}"')

    def list_sources(self) -> list[dict]:
        self._ensure_connection()
        meta = self._store.metadata_column
        sql = (
            f'SELECT JSON_VALUE("{meta}", \'$.source\') AS SRC,'
            f' MAX(JSON_VALUE("{meta}", \'$.process_area\')),'
            f' MAX(JSON_VALUE("{meta}", \'$.language\')),'
            f' COUNT(*)'
            f' FROM "{self._store.table_name}"'
            f' GROUP BY JSON_VALUE("{meta}", \'$.source\')'
            f' ORDER BY SRC'
        )
        cur = self._conn.cursor()
        try:
            cur.execute(sql)
            rows = cur.fetchall()
        finally:
            cur.close()
        return [
            {
                "source": row[0] or "unknown",
                "process_area": row[1] or "general",
                "language": row[2] or "en",
                "chunks": int(row[3]),
            }
            for row in rows
        ]

    def _sql_scalar(self, sql: str, params: list | None = None) -> int:
        cur = self._conn.cursor()
        try:
            cur.execute(sql, params or [])
            return int(cur.fetchone()[0])
        finally:
            cur.close()
