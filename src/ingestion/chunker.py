"""
Chunker: splits raw pages into overlapping chunks and enriches metadata.

Strategy:
  1. MarkdownHeaderTextSplitter first — respects ## headings so sections
     like "## Contact" stay as their own coherent chunk, not merged with
     adjacent sections.
  2. RecursiveCharacterTextSplitter second — breaks any section that is
     still too large (> chunk_size) into overlapping sub-chunks.

This two-pass approach fixes the classic "contact info diluted by
surrounding content" retrieval failure.
"""

from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from src.config import settings


PROCESS_AREA_KEYWORDS: dict[str, list[str]] = {
    "procure-to-pay": [
        "purchase requisition", "purchase order", "goods receipt", "invoice",
        "vendor", "bestellung", "wareneingang", "rechnung", "lieferant",
        "pr ", "po ", "miro", "me21", "me51",
    ],
    "order-to-cash": [
        "sales order", "delivery", "billing", "customer", "quotation",
        "auftrag", "lieferung", "faktura", "kunde", "angebot",
        "va01", "vl01", "vf01", "sd ",
    ],
    "finance": [
        "general ledger", "cost center", "profit center", "posting", "period",
        "buchung", "kostenstelle", "profitcenter", "fiori", "f-02", "fb50",
        "asset", "depreciation", "anlage",
    ],
    "inventory": [
        "material", "stock", "warehouse", "transfer order", "storage location",
        "bestand", "lager", "umlagerung", "mm60", "mb51",
        "inventory", "warehouse queries",
    ],
    "hr": [
        "employee", "payroll", "leave", "time", "personnel",
        "mitarbeiter", "gehalt", "urlaub", "zeitwirtschaft",
    ],
}

# Headers used to split Markdown docs into sections before embedding.
# Each section becomes its own chunk — keeps contact, overview, steps separate.
MARKDOWN_HEADERS = [
    ("#", "h1"),
    ("##", "h2"),
    ("###", "h3"),
]


def detect_process_area(text: str) -> str:
    """Return the most likely SAP process area based on keyword frequency."""
    text_lower = text.lower()
    scores: dict[str, int] = {}
    for area, keywords in PROCESS_AREA_KEYWORDS.items():
        scores[area] = sum(1 for kw in keywords if kw in text_lower)
    best = max(scores, key=lambda a: scores[a])
    return best if scores[best] > 0 else "general"


def _is_markdown(content: str) -> bool:
    """Heuristic: does this look like Markdown?"""
    return any(line.startswith("#") for line in content.splitlines()[:20])


def _split_markdown(content: str, source: str, base_meta: dict) -> list[dict]:
    """
    Two-pass split for Markdown:
      Pass 1 — MarkdownHeaderTextSplitter splits on ##/### headings.
      Pass 2 — RecursiveCharacterTextSplitter breaks oversized sections.

    Each resulting chunk carries the section heading in its content
    so the embedding understands what section it came from.
    """
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=MARKDOWN_HEADERS,
        strip_headers=False,   # keep headers IN the chunk text for embedding context
    )
    char_splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    header_chunks = header_splitter.split_text(content)
    chunks = []

    for hc in header_chunks:
        text = hc.page_content.strip()
        if len(text) < 40:
            continue

        if len(text) <= settings.chunk_size:
            # Section fits in one chunk — keep it whole
            chunks.append({
                "content": text,
                **base_meta,
                "process_area": base_meta.get("process_area") or detect_process_area(text),
            })
        else:
            # Section is too large — break it up with overlap
            sub_texts = char_splitter.split_text(text)
            for sub in sub_texts:
                if len(sub.strip()) < 40:
                    continue
                chunks.append({
                    "content": sub.strip(),
                    **base_meta,
                    "process_area": base_meta.get("process_area") or detect_process_area(sub),
                })

    return chunks


def _split_plain(content: str, base_meta: dict) -> list[dict]:
    """Fallback for non-Markdown content (PDF extracted text, DOCX, etc.)."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    texts = splitter.split_text(content)
    chunks = []
    for text in texts:
        text = text.strip()
        if len(text) < 40:
            continue
        chunks.append({
            "content": text,
            **base_meta,
            "process_area": base_meta.get("process_area") or detect_process_area(text),
        })
    return chunks


def chunk_pages(
    pages: list[dict],
    process_area: str | None = None,
) -> list[dict]:
    """
    Split pages into retrieval-ready chunks with full metadata.

    process_area: override auto-detection — pass when you know the
                  document type (e.g. bulk ingesting a P2P folder).
    """
    all_chunks = []

    for page in pages:
        content = page["content"]
        base_meta = {
            "source": page.get("source", "unknown"),
            "page": page.get("page"),
            "language": page.get("detected_language", "en"),
            "process_area": process_area,   # None = auto-detect per chunk
        }

        if _is_markdown(content):
            chunks = _split_markdown(content, page.get("source", ""), base_meta)
        else:
            chunks = _split_plain(content, base_meta)

        all_chunks.extend(chunks)

    return all_chunks
