"""
Document loaders. Each returns a list of raw page dicts:
  {content, source, page?, detected_language}

Add new loaders here as needed (Confluence API, SharePoint Graph, etc.)
"""

import re
from pathlib import Path


def _detect_language(text: str) -> str:
    """Simple heuristic — good enough for German vs English."""
    german_words = {"der", "die", "das", "und", "ist", "nicht", "für", "mit", "von", "zu"}
    words = set(text.lower().split()[:200])
    if len(words & german_words) >= 3:
        return "de"
    return "en"


def load_pdf(file_path: str | Path) -> list[dict]:
    from pypdf import PdfReader

    path = Path(file_path)
    reader = PdfReader(str(path))
    pages = []

    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        text = text.strip()
        if len(text) < 50:        # skip near-empty pages
            continue
        pages.append({
            "content": text,
            "source": path.name,
            "page": i + 1,
            "detected_language": _detect_language(text),
        })

    return pages


def load_docx(file_path: str | Path) -> list[dict]:
    from docx import Document

    path = Path(file_path)
    doc = Document(str(path))

    full_text = "\n".join(
        para.text for para in doc.paragraphs if para.text.strip()
    )

    return [{
        "content": full_text,
        "source": path.name,
        "page": None,
        "detected_language": _detect_language(full_text),
    }]


def load_html(file_path: str | Path) -> list[dict]:
    from bs4 import BeautifulSoup

    path = Path(file_path)
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")

    # Remove nav, header, footer noise
    for tag in soup(["nav", "header", "footer", "script", "style"]):
        tag.decompose()

    text = soup.get_text(separator="\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return [{
        "content": text,
        "source": path.name,
        "page": None,
        "detected_language": _detect_language(text),
    }]


def load_text(file_path: str | Path) -> list[dict]:
    path = Path(file_path)
    text = path.read_text(encoding="utf-8")
    return [{
        "content": text,
        "source": path.name,
        "page": None,
        "detected_language": _detect_language(text),
    }]


def load_file(file_path: str | Path) -> list[dict]:
    """Auto-detect format and dispatch to correct loader."""
    path = Path(file_path)
    suffix = path.suffix.lower()

    loaders = {
        ".pdf": load_pdf,
        ".docx": load_docx,
        ".doc": load_docx,
        ".html": load_html,
        ".htm": load_html,
        ".txt": load_text,
        ".md": load_text,
    }

    loader = loaders.get(suffix)
    if not loader:
        raise ValueError(f"Unsupported file type: {suffix}")

    return loader(path)


def load_directory(dir_path: str | Path, recursive: bool = True) -> list[dict]:
    """Load all supported documents from a directory."""
    path = Path(dir_path)
    pattern = "**/*" if recursive else "*"
    supported = {".pdf", ".docx", ".doc", ".html", ".htm", ".txt", ".md"}

    all_pages = []
    for file in sorted(path.glob(pattern)):
        if file.suffix.lower() in supported and file.is_file():
            try:
                pages = load_file(file)
                all_pages.extend(pages)
                print(f"  Loaded {file.name} — {len(pages)} page(s)")
            except Exception as e:
                print(f"  Warning: skipped {file.name} — {e}")

    return all_pages
