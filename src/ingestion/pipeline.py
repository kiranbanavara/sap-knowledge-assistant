"""
Ingestion pipeline — orchestrates load → chunk → store.

Usage (from CLI or API):
    from src.ingestion.pipeline import ingest_directory, ingest_file, sync_directory

    # One-shot ingestion (accumulates; no change detection)
    result = ingest_directory("./data/client_docs", process_area="procure-to-pay")

    # Incremental sync via hash manifest — re-ingest only what changed,
    # delete chunks for files that were removed.
    result = sync_directory("./data/client_docs")
"""

from collections import Counter
from pathlib import Path

from src.config import settings
from src.ingestion.loaders import load_file, load_directory
from src.ingestion.chunker import chunk_pages
from src.ingestion.manifest import (
    DocumentManifest,
    hash_file,
    scan_directory,
)
from src.vectorstore import get_vector_store


def ingest_file(
    file_path: str | Path,
    process_area: str | None = None,
) -> dict:
    """Ingest a single file into the vector store."""
    store = get_vector_store()

    pages = load_file(file_path)
    chunks = chunk_pages(pages, process_area=process_area)

    if not chunks:
        return {"files_processed": 1, "chunks_stored": 0, "skipped": 1}

    stored = store.add_documents(chunks)

    return {
        "files_processed": 1,
        "chunks_stored": stored,
        "skipped": 0,
        "source": Path(file_path).name,
    }


def ingest_directory(
    dir_path: str | Path,
    process_area: str | None = None,
    recursive: bool = True,
) -> dict:
    """Ingest all supported documents from a directory."""
    store = get_vector_store()

    pages = load_directory(dir_path, recursive=recursive)
    if not pages:
        return {"files_processed": 0, "chunks_stored": 0, "skipped": 0}

    chunks = chunk_pages(pages, process_area=process_area)

    stored = store.add_documents(chunks)

    sources = {p["source"] for p in pages}
    return {
        "files_processed": len(sources),
        "chunks_stored": stored,
        "skipped": 0,
    }


def ingest_bytes(
    file_bytes: bytes,
    filename: str,
    process_area: str | None = None,
) -> dict:
    """Ingest a file received via API upload (bytes)."""
    import tempfile

    # The file must carry its real name inside the temp dir: loaders write
    # Path.name into chunk metadata as `source`, which citations, the
    # document list and delete_by_source all key on.
    safe_name = Path(filename).name or "upload"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir) / safe_name
        tmp_path.write_bytes(file_bytes)
        result = ingest_file(tmp_path, process_area=process_area)

    result["source"] = safe_name
    return result


# ── Sync pipeline (manifest-aware) ─────────────────────────────────────────


def sync_directory(
    dir_path: str | Path,
    process_area: str | None = None,
    manifest_path: str | Path | None = None,
    recursive: bool = True,
) -> dict:
    """
    Hash every file under `dir_path`, diff against the manifest, then:

      • new file    → ingest
      • hash changed → delete old chunks (by source) → re-ingest
      • file deleted → delete old chunks
      • unchanged   → skip

    The manifest is persisted after every successful per-file action, so
    an interruption leaves the on-disk state consistent with the vector
    store (no "manifest says ingested, chunks missing" drift).

    Returns a report dict with counts and per-category source lists.
    """
    manifest = DocumentManifest(manifest_path or settings.manifest_path).load()
    store = get_vector_store()

    dir_path = Path(dir_path)
    if not dir_path.exists():
        raise FileNotFoundError(f"Directory not found: {dir_path}")

    current = scan_directory(dir_path, recursive=recursive)
    diff = manifest.diff(current)

    chunks_added = 0
    chunks_deleted = 0

    file_index = _index_files_by_name(dir_path, recursive=recursive)

    # 1. Deletions — files removed from disk since last sync.
    for source in diff.deleted:
        chunks_deleted += store.delete_by_source(source)
        manifest.remove(source)
        manifest.save()

    # 2. Changes — delete old chunks first, then re-ingest.
    for source in diff.changed:
        chunks_deleted += store.delete_by_source(source)
        added, area = _ingest_single(file_index[source], process_area)
        chunks_added += added
        manifest.upsert(
            source,
            hash=current[source],
            chunk_count=added,
            process_area=area,
        )
        manifest.save()

    # 3. New files.
    for source in diff.new:
        added, area = _ingest_single(file_index[source], process_area)
        chunks_added += added
        manifest.upsert(
            source,
            hash=current[source],
            chunk_count=added,
            process_area=area,
        )
        manifest.save()

    return {
        "scanned": len(current),
        "new": diff.new,
        "changed": diff.changed,
        "deleted": diff.deleted,
        "unchanged": diff.unchanged,
        "chunks_added": chunks_added,
        "chunks_deleted": chunks_deleted,
        "manifest_path": str(manifest.path),
    }


def _index_files_by_name(dir_path: Path, recursive: bool) -> dict[str, Path]:
    """Map source basename → full path. Matches scan_directory's key scheme."""
    from src.ingestion.manifest import SUPPORTED_SUFFIXES

    pattern = "**/*" if recursive else "*"
    return {
        f.name: f
        for f in sorted(dir_path.glob(pattern))
        if f.is_file() and f.suffix.lower() in SUPPORTED_SUFFIXES
    }


def _ingest_single(
    file_path: Path,
    process_area: str | None,
) -> tuple[int, str | None]:
    """
    Load → chunk → store one file. Returns (chunks_stored, resolved_area).
    `resolved_area` is the override if supplied, else the modal area across
    chunks (captured for the manifest so it is not just "auto").
    """
    store = get_vector_store()

    pages = load_file(file_path)
    chunks = chunk_pages(pages, process_area=process_area)

    if not chunks:
        return 0, process_area

    stored = store.add_documents(chunks)

    if process_area is not None:
        return stored, process_area

    area_counts = Counter(c.get("process_area", "general") for c in chunks)
    modal_area = area_counts.most_common(1)[0][0]
    return stored, modal_area
