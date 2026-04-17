"""
Tests for the document-manifest layer and the sync_directory pipeline.

These tests stub the vector store so no API keys or network calls are
required — we only want to verify the orchestration logic: hash diffing,
which files are ingested vs. deleted, and manifest persistence.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.ingestion.manifest import (
    DocumentManifest,
    ManifestDiff,
    hash_bytes,
    hash_file,
    scan_directory,
)


# ── Hashing ────────────────────────────────────────────────────────────────


class TestHashing:

    def test_hash_bytes_is_sha256(self):
        assert hash_bytes(b"") == (
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        )

    def test_hash_file_matches_bytes(self, tmp_path):
        content = b"SAP procurement guide\n"
        f = tmp_path / "guide.md"
        f.write_bytes(content)
        assert hash_file(f) == hash_bytes(content)

    def test_hash_changes_when_content_changes(self, tmp_path):
        f = tmp_path / "a.md"
        f.write_text("v1")
        h1 = hash_file(f)
        f.write_text("v2")
        h2 = hash_file(f)
        assert h1 != h2


class TestScanDirectory:

    def test_only_supported_suffixes(self, tmp_path):
        (tmp_path / "a.md").write_text("# one")
        (tmp_path / "b.txt").write_text("two")
        (tmp_path / "c.xlsx").write_text("ignored")
        (tmp_path / "d.DS_Store").write_text("ignored")
        files = scan_directory(tmp_path)
        assert set(files) == {"a.md", "b.txt"}

    def test_recursive(self, tmp_path):
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "nested.md").write_text("content")
        (tmp_path / "top.md").write_text("content")
        files = scan_directory(tmp_path, recursive=True)
        assert set(files) == {"top.md", "nested.md"}


# ── Manifest persistence + diff ────────────────────────────────────────────


class TestDocumentManifest:

    def test_load_missing_file_is_empty(self, tmp_path):
        m = DocumentManifest(tmp_path / "manifest.json").load()
        assert m.all_sources() == set()

    def test_save_and_reload_round_trip(self, tmp_path):
        path = tmp_path / "manifest.json"
        m = DocumentManifest(path).load()
        m.upsert("a.md", hash="h1", chunk_count=3, process_area="finance")
        m.save()

        reloaded = DocumentManifest(path).load()
        entry = reloaded.get("a.md")
        assert entry["hash"] == "h1"
        assert entry["chunk_count"] == 3
        assert entry["process_area"] == "finance"
        assert "ingested_at" in entry

    def test_save_is_atomic(self, tmp_path):
        """A .tmp file must not be left behind after save()."""
        path = tmp_path / "manifest.json"
        m = DocumentManifest(path).load()
        m.upsert("a.md", hash="h1", chunk_count=1, process_area=None)
        m.save()
        assert path.exists()
        assert not path.with_suffix(path.suffix + ".tmp").exists()

    def test_remove(self, tmp_path):
        m = DocumentManifest(tmp_path / "m.json").load()
        m.upsert("a.md", hash="h1", chunk_count=1, process_area=None)
        m.remove("a.md")
        assert m.get("a.md") is None

    def test_diff_categorises_correctly(self, tmp_path):
        m = DocumentManifest(tmp_path / "m.json").load()
        m.upsert("existing_same.md", hash="h1", chunk_count=1, process_area=None)
        m.upsert("existing_changed.md", hash="old", chunk_count=1, process_area=None)
        m.upsert("gone.md", hash="h3", chunk_count=1, process_area=None)

        current = {
            "existing_same.md": "h1",
            "existing_changed.md": "new",
            "brand_new.md": "h4",
        }
        diff = m.diff(current)
        assert diff.new == ["brand_new.md"]
        assert diff.changed == ["existing_changed.md"]
        assert diff.deleted == ["gone.md"]
        assert diff.unchanged == ["existing_same.md"]

    def test_empty_diff_has_no_work(self, tmp_path):
        m = DocumentManifest(tmp_path / "m.json").load()
        m.upsert("a.md", hash="h1", chunk_count=1, process_area=None)
        diff = m.diff({"a.md": "h1"})
        assert not diff.has_work()


# ── sync_directory orchestration ───────────────────────────────────────────


@pytest.fixture
def fake_store():
    """A stand-in vector store that records add/delete calls."""
    store = MagicMock()
    store.add_documents.side_effect = lambda docs: len(docs)
    store.delete_by_source.return_value = 0
    return store


@pytest.fixture
def sync_env(tmp_path, fake_store):
    """Patch the pipeline's vector store + loader/chunker to be deterministic."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    manifest_path = tmp_path / "manifest.json"

    def fake_load(path):
        text = Path(path).read_text()
        return [{
            "content": text,
            "source": Path(path).name,
            "page": None,
            "detected_language": "en",
        }]

    def fake_chunk(pages, process_area=None):
        return [
            {
                "content": p["content"],
                "source": p["source"],
                "page": None,
                "language": "en",
                "process_area": process_area or "general",
            }
            for p in pages
            if len(p["content"]) >= 1
        ]

    with patch("src.ingestion.pipeline.get_vector_store", return_value=fake_store), \
         patch("src.ingestion.pipeline.load_file", side_effect=fake_load), \
         patch("src.ingestion.pipeline.chunk_pages", side_effect=fake_chunk):
        yield docs_dir, manifest_path, fake_store


class TestSyncDirectory:

    def test_first_run_ingests_everything(self, sync_env):
        from src.ingestion.pipeline import sync_directory

        docs_dir, manifest_path, store = sync_env
        (docs_dir / "a.md").write_text("alpha")
        (docs_dir / "b.md").write_text("beta")

        result = sync_directory(docs_dir, manifest_path=manifest_path)

        assert result["scanned"] == 2
        assert sorted(result["new"]) == ["a.md", "b.md"]
        assert result["changed"] == []
        assert result["deleted"] == []
        assert result["chunks_added"] == 2
        assert result["chunks_deleted"] == 0
        store.delete_by_source.assert_not_called()
        assert manifest_path.exists()

    def test_unchanged_files_are_skipped(self, sync_env):
        from src.ingestion.pipeline import sync_directory

        docs_dir, manifest_path, store = sync_env
        (docs_dir / "a.md").write_text("alpha")
        sync_directory(docs_dir, manifest_path=manifest_path)

        store.reset_mock()
        result = sync_directory(docs_dir, manifest_path=manifest_path)

        assert result["unchanged"] == ["a.md"]
        assert result["chunks_added"] == 0
        store.add_documents.assert_not_called()
        store.delete_by_source.assert_not_called()

    def test_changed_file_triggers_delete_then_reingest(self, sync_env):
        from src.ingestion.pipeline import sync_directory

        docs_dir, manifest_path, store = sync_env
        f = docs_dir / "a.md"
        f.write_text("alpha")
        sync_directory(docs_dir, manifest_path=manifest_path)

        # Simulate old chunks being present so delete_by_source reports a count
        store.delete_by_source.return_value = 3
        store.reset_mock()
        store.delete_by_source.return_value = 3
        store.add_documents.side_effect = lambda docs: len(docs)

        f.write_text("alpha-v2")
        result = sync_directory(docs_dir, manifest_path=manifest_path)

        assert result["changed"] == ["a.md"]
        assert result["chunks_deleted"] == 3
        store.delete_by_source.assert_called_once_with("a.md")
        # Delete must precede re-ingest
        call_names = [c[0] for c in store.method_calls]
        assert call_names.index("delete_by_source") < call_names.index("add_documents")

    def test_deleted_file_removes_chunks_and_manifest_entry(self, sync_env):
        from src.ingestion.pipeline import sync_directory
        from src.ingestion.manifest import DocumentManifest

        docs_dir, manifest_path, store = sync_env
        (docs_dir / "a.md").write_text("alpha")
        sync_directory(docs_dir, manifest_path=manifest_path)

        (docs_dir / "a.md").unlink()
        store.reset_mock()
        store.delete_by_source.return_value = 4

        result = sync_directory(docs_dir, manifest_path=manifest_path)

        assert result["deleted"] == ["a.md"]
        assert result["chunks_deleted"] == 4
        store.delete_by_source.assert_called_once_with("a.md")
        store.add_documents.assert_not_called()

        reloaded = DocumentManifest(manifest_path).load()
        assert reloaded.get("a.md") is None

    def test_missing_directory_raises(self, tmp_path):
        from src.ingestion.pipeline import sync_directory
        with pytest.raises(FileNotFoundError):
            sync_directory(tmp_path / "nope", manifest_path=tmp_path / "m.json")
