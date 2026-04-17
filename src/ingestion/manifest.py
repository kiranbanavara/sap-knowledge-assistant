"""
Document manifest — a lightweight registry that tracks each source file's
SHA-256 hash, so re-ingestion can detect changes, delete stale chunks, and
embed only what is actually new or modified.

The vector store itself has no concept of "source files". Without this
registry, re-running ingestion on a changed document creates duplicate
chunks (old + new coexist) and the retriever may return the stale one.

Schema (on disk at settings.manifest_path):

    {
      "version": 1,
      "updated_at": "2026-04-17T20:00:00Z",
      "files": {
        "purchase_requisition_guide.md": {
          "hash": "a1b2c3...",
          "ingested_at": "2026-04-17T20:00:00Z",
          "chunk_count": 8,
          "process_area": "procure-to-pay"
        }
      }
    }
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


MANIFEST_VERSION = 1
SUPPORTED_SUFFIXES = {".pdf", ".docx", ".doc", ".html", ".htm", ".txt", ".md"}


def hash_bytes(data: bytes) -> str:
    """SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def hash_file(path: str | Path, chunk_size: int = 65536) -> str:
    """SHA-256 hex digest of a file, streamed so large files stay bounded in memory."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def scan_directory(dir_path: str | Path, recursive: bool = True) -> dict[str, str]:
    """
    Walk a source folder and return {source_name: sha256} for every
    supported document. `source_name` matches the value stored in
    chunk metadata (Path.name — i.e. the basename).
    """
    path = Path(dir_path)
    pattern = "**/*" if recursive else "*"

    files: dict[str, str] = {}
    for file in sorted(path.glob(pattern)):
        if not file.is_file():
            continue
        if file.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        files[file.name] = hash_file(file)
    return files


@dataclass
class ManifestDiff:
    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)

    def has_work(self) -> bool:
        return bool(self.new or self.changed or self.deleted)


class DocumentManifest:
    """
    Persistent index of source files that have been ingested.

    The manifest key is the source basename (matches the `source`
    metadata written onto each chunk, which is what the vector store's
    `delete_by_source` filter targets).
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._files: dict[str, dict] = {}
        self._loaded = False

    # ── persistence ──────────────────────────────────────────────────

    def load(self) -> "DocumentManifest":
        if self.path.exists():
            with open(self.path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            self._files = payload.get("files", {})
        else:
            self._files = {}
        self._loaded = True
        return self

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": MANIFEST_VERSION,
            "updated_at": _now_iso(),
            "files": self._files,
        }
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, sort_keys=True)
            f.write("\n")
        tmp.replace(self.path)

    # ── queries ──────────────────────────────────────────────────────

    def get(self, source: str) -> dict | None:
        return self._files.get(source)

    def all_sources(self) -> set[str]:
        return set(self._files.keys())

    def diff(self, current: dict[str, str]) -> ManifestDiff:
        """
        Compare a freshly scanned {source: hash} map against the stored
        manifest and categorise each source as new / changed / deleted /
        unchanged.
        """
        result = ManifestDiff()
        recorded = self._files

        for source, h in current.items():
            entry = recorded.get(source)
            if entry is None:
                result.new.append(source)
            elif entry.get("hash") != h:
                result.changed.append(source)
            else:
                result.unchanged.append(source)

        for source in recorded:
            if source not in current:
                result.deleted.append(source)

        result.new.sort()
        result.changed.sort()
        result.deleted.sort()
        result.unchanged.sort()
        return result

    # ── mutations ────────────────────────────────────────────────────

    def upsert(
        self,
        source: str,
        *,
        hash: str,
        chunk_count: int,
        process_area: str | None,
    ) -> None:
        self._files[source] = {
            "hash": hash,
            "ingested_at": _now_iso(),
            "chunk_count": chunk_count,
            "process_area": process_area or "auto",
        }

    def remove(self, source: str) -> None:
        self._files.pop(source, None)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
