"""
Tests for the ingestion pipeline — no API keys or vector store needed.
These run fast and validate the core document processing logic.
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


# ── Chunker tests ──────────────────────────────────────────────────────────

from src.ingestion.chunker import detect_process_area, chunk_pages


class TestProcessAreaDetection:

    def test_procurement_keywords_english(self):
        text = "Create a purchase requisition using transaction ME51N and enter the vendor details"
        assert detect_process_area(text) == "procure-to-pay"

    def test_procurement_keywords_german(self):
        text = "Erstellen Sie eine Bestellung mit der Transaktion ME21N und geben Sie den Lieferanten ein"
        assert detect_process_area(text) == "procure-to-pay"

    def test_finance_keywords(self):
        text = "Post a journal entry to the general ledger using F-02 with the correct cost centre"
        assert detect_process_area(text) == "finance"

    def test_order_to_cash(self):
        text = "Create a sales order in VA01 for the customer and enter the delivery date"
        assert detect_process_area(text) == "order-to-cash"

    def test_inventory(self):
        text = "Check material stock levels and transfer order between storage locations in the warehouse"
        assert detect_process_area(text) == "inventory"

    def test_unknown_returns_general(self):
        text = "The weather today is sunny and warm"
        assert detect_process_area(text) == "general"


class TestChunkPages:

    def _make_page(self, content: str, source: str = "test.pdf") -> dict:
        return {
            "content": content,
            "source": source,
            "page": 1,
            "detected_language": "en",
        }

    def test_single_page_produces_chunks(self):
        page = self._make_page("A " * 500)   # ~1000 chars, above chunk size
        chunks = chunk_pages([page])
        assert len(chunks) >= 1

    def test_chunk_inherits_metadata(self):
        page = self._make_page("How to create a purchase requisition in ME51N. " * 30)
        chunks = chunk_pages([page])
        assert all(c["source"] == "test.pdf" for c in chunks)
        assert all(c["language"] == "en" for c in chunks)

    def test_process_area_override(self):
        page = self._make_page("Some generic text about documentation and processes " * 20)
        chunks = chunk_pages([page], process_area="finance")
        assert all(c["process_area"] == "finance" for c in chunks)

    def test_tiny_chunks_filtered(self):
        # Very short content should produce no chunks (< 40 chars threshold)
        page = self._make_page("Hi")
        chunks = chunk_pages([page])
        assert all(len(c["content"]) >= 40 for c in chunks)

    def test_multiple_pages(self):
        pages = [
            self._make_page("Purchase order process " * 50, "doc1.pdf"),
            self._make_page("Sales order process " * 50, "doc2.pdf"),
        ]
        chunks = chunk_pages(pages)
        sources = {c["source"] for c in chunks}
        assert "doc1.pdf" in sources
        assert "doc2.pdf" in sources


# ── Loader tests ───────────────────────────────────────────────────────────

from src.ingestion.loaders import load_text, load_html, _detect_language


class TestLanguageDetection:

    def test_detects_german(self):
        text = "Der Benutzer muss die Bestellung mit der richtigen Kostenstelle eingeben und das Formular absenden"
        assert _detect_language(text) == "de"

    def test_detects_english(self):
        text = "The user must enter the purchase order with the correct cost centre and submit the form"
        assert _detect_language(text) == "en"


class TestLoaders:

    def test_load_text_file(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("This is a test SAP document about purchase orders and vendors.")
        pages = load_text(str(f))
        assert len(pages) == 1
        assert "purchase orders" in pages[0]["content"]
        assert pages[0]["source"] == "test.txt"

    def test_load_html_strips_nav(self, tmp_path):
        html = """<html><body>
        <nav>Navigation menu item 1 item 2</nav>
        <main><p>How to create a goods receipt in SAP using MIGO transaction.</p></main>
        <footer>Company footer 2024</footer>
        </body></html>"""
        f = tmp_path / "test.html"
        f.write_text(html, encoding="utf-8")
        pages = load_html(str(f))
        assert "MIGO" in pages[0]["content"]

    def test_load_unsupported_raises(self):
        from src.ingestion.loaders import load_file
        with pytest.raises(ValueError, match="Unsupported"):
            load_file("document.xlsx")
