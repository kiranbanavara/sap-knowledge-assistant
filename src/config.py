import json
import os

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
    # When set, /chat and /ingest require this value in the X-API-Key header.
    # Empty (default) disables auth — local dev and tests run open.
    api_key: str = ""
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]


def hana_credentials_from_vcap(raw_vcap: str | None) -> dict | None:
    """
    Extract HANA DB credentials from a Cloud Foundry VCAP_SERVICES payload.

    Matches the first hana-flavoured binding that actually carries DB
    credentials: a `hana` (hdi-shared/schema) instance or a user-provided
    service named/tagged "hana". The `hana-cloud` admin binding exposes only
    host + OAuth credentials (no DB user), so the host/user/password check
    skips it.
    """
    if not raw_vcap:
        return None
    try:
        services = json.loads(raw_vcap)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(services, dict):
        return None

    for label, instances in services.items():
        if not isinstance(instances, list):
            continue
        for inst in instances:
            creds = inst.get("credentials") or {}
            tags = inst.get("tags") or []
            name = inst.get("name") or ""
            hana_flavoured = (
                "hana" in label.lower()
                or "hana" in name.lower()
                or any("hana" in str(t).lower() for t in tags)
            )
            if not hana_flavoured:
                continue
            if not all(creds.get(k) for k in ("host", "user", "password")):
                continue
            return {
                "hana_host": creds["host"],
                "hana_port": int(creds.get("port") or 443),
                "hana_user": creds["user"],
                "hana_password": creds["password"],
            }
    return None


def apply_vcap_credentials(settings: Settings) -> Settings:
    """
    On Cloud Foundry, fill HANA settings from the bound service.
    Explicitly set env vars / .env values win over the binding.
    """
    if settings.hana_host:
        return settings
    creds = hana_credentials_from_vcap(os.environ.get("VCAP_SERVICES"))
    if creds:
        for key, value in creds.items():
            setattr(settings, key, value)
    return settings


settings = apply_vcap_credentials(Settings())
