from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class SearchResult:
    content: str
    source: str
    process_area: str
    language: str
    score: float
    page: int | None = None


class VectorStoreBase(ABC):
    """
    Abstract interface for the vector store layer.

    Implementations:
      - ChromaVectorStore  (chroma_store.py)  — default, local, great for demos
      - HanaVectorStore    (hana_store.py)    — for SAP BTP production deployments

    To swap: change vector_store=chroma → vector_store=hana in .env.
    Nothing else in the codebase changes.
    """

    @abstractmethod
    def add_documents(self, docs: list[dict]) -> int:
        """Embed and store documents. Returns count added."""
        ...

    @abstractmethod
    def similarity_search(
        self,
        query: str,
        k: int = 6,
        process_area: str | None = None,
        language: str | None = None,
    ) -> list[SearchResult]:
        """Return top-k semantically similar chunks, optionally filtered."""
        ...

    @abstractmethod
    def delete_collection(self) -> None:
        """Drop the collection — useful for re-ingestion."""
        ...

    @abstractmethod
    def delete_by_source(self, source: str) -> int:
        """
        Delete all chunks whose metadata.source matches `source`.
        Returns the number of chunks removed. Safe to call when no
        chunks match (returns 0).
        """
        ...

    @abstractmethod
    def count(self) -> int:
        """Return number of chunks currently stored."""
        ...

    @abstractmethod
    def list_sources(self) -> list[dict]:
        """
        Return one entry per ingested source file, aggregated over its chunks:
        {source, process_area, language, chunks}. Sorted by source.
        """
        ...
