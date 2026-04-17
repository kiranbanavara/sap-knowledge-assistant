from src.config import settings
from src.vectorstore.base import VectorStoreBase, SearchResult


def get_vector_store() -> VectorStoreBase:
    """
    Returns the configured vector store.
    Controlled by vector_store= in .env (chroma | hana).
    """
    if settings.vector_store == "hana":
        from src.vectorstore.hana_store import HanaVectorStore
        return HanaVectorStore()

    from src.vectorstore.chroma_store import ChromaVectorStore
    return ChromaVectorStore()


__all__ = ["get_vector_store", "VectorStoreBase", "SearchResult"]
