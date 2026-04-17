from pydantic_settings import BaseSettings
from pydantic import ConfigDict
from typing import Literal


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env", env_file_encoding="utf-8")

    # LLM
    anthropic_api_key: str = "sk-placeholder"
    llm_model: str = "claude-haiku-4-5-20251001"

    # Embeddings (OpenAI text-embedding-3-small is best value for RAG)
    openai_api_key: str = "sk-placeholder"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536

    # Vector store — switch to "hana" for SAP deployments
    vector_store: Literal["chroma", "hana"] = "chroma"

    # ChromaDB
    chroma_persist_dir: str = "./data/chroma_db"
    chroma_collection: str = "sap_knowledge"

    # Document manifest — tracks each source file's hash so re-ingestion
    # can detect changes and delete the old chunks before re-embedding.
    manifest_path: str = "./data/manifest.json"

    # SAP HANA Vector (only needed when vector_store = "hana")
    hana_host: str = ""
    hana_port: int = 443
    hana_user: str = ""
    hana_password: str = ""
    hana_table: str = "SAP_KNOWLEDGE"

    # Chunking
    chunk_size: int = 800
    chunk_overlap: int = 120

    # Retrieval
    retrieval_k: int = 6
    retrieval_score_threshold: float = 0.10

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]


settings = Settings()
