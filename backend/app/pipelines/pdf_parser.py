"""PDF validation and text extraction with page provenance (PyMuPDF)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from app.core.errors import ValidationError
from app.core.logging import get_logger

logger = get_logger(__name__)

DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>,;)\]]+", re.IGNORECASE)
_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00a0": " ",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
}


@dataclass
class ParsedPage:
    number: int
    text: str
    start: int
    end: int


@dataclass
class ParsedDocument:
    full_text: str
    pages: list[ParsedPage]
    page_count: int
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    doi: str | None = None
    warnings: list[str] = field(default_factory=list)

    def page_for_offset(self, offset: int | None) -> int | None:
        if offset is None or not self.pages:
            return None
        for page in self.pages:
            if page.start <= offset <= page.end + 1:
                return page.number
        if offset < self.pages[0].start:
            return self.pages[0].number
        return self.pages[-1].number


def clean_text(text: str) -> str:
    """Normalise ligatures/quotes/whitespace and de-hyphenate line breaks."""
    for src, dst in _LIGATURES.items():
        text = text.replace(src, dst)
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # De-hyphenate words split across lines: "represen-\ntation" -> "representation"
    text = re.sub(r"(\w)-\n(\w)", lambda m: m.group(1) + m.group(2) if m.group(2).islower() else m.group(0), text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def validate_pdf_bytes(data: bytes, *, max_bytes: int) -> None:
    if not data:
        raise ValidationError("Uploaded file is empty.")
    if len(data) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        raise ValidationError(f"PDF exceeds the {mb:.0f} MB upload limit.")
    if b"%PDF" not in data[:1024]:
        raise ValidationError("File is not a valid PDF (missing %PDF header).")


def _clean_pdf_metadata_title(raw: str | None) -> str | None:
    if not raw:
        return None
    title = re.sub(r"\s+", " ", raw).strip()
    low = title.lower()
    if len(title) < 8 or len(title) > 400:
        return None
    if low in {"untitled", "title", "document", "paper"} or low.endswith((".doc", ".docx", ".tex", ".pdf")):
        return None
    if "microsoft word" in low or low.startswith("arxiv"):
        return None
    return title


def _heuristic_title(doc) -> str | None:  # type: ignore[no-untyped-def]
    """Largest-font text block on page 1 — a standard open-source PDF heuristic."""
    try:
        page = doc[0]
        data = page.get_text("dict")
    except Exception:  # pragma: no cover - defensive
        return None
    lines: list[tuple[float, float, str]] = []
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = " ".join("".join(s.get("text", "") for s in spans).split())
            if len(text) < 6:
                continue
            size = max((float(s.get("size", 0)) for s in spans), default=0.0)
            lines.append((size, float(line.get("bbox", [0, 0, 0, 0])[1]), text))
    if not lines:
        return None
    max_size = max(s for s, _, _ in lines)
    if max_size < 10:
        return None
    title_lines = [ln for ln in lines if abs(ln[0] - max_size) < 0.8 and len(ln[2]) <= 180]
    title_lines.sort(key=lambda ln: ln[1])
    title = " ".join(t for _, _, t in title_lines[:4]).strip()
    if 8 <= len(title) <= 400:
        return title
    return None


def _split_metadata_authors(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"\s*(?:;|\band\b|,)\s*", raw)
    return [p.strip() for p in parts if 2 <= len(p.strip()) <= 80]


def parse_pdf_bytes(data: bytes, *, max_pages: int = 80) -> ParsedDocument:
    """Extract text per page. Raises ValidationError for unusable PDFs."""
    try:
        import pymupdf
    except ImportError:  # pragma: no cover
        try:
            import fitz as pymupdf  # type: ignore[no-redef]
        except ImportError as exc:
            raise ValidationError("PDF parsing requires PyMuPDF (pip install PyMuPDF).") from exc

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ValidationError("PDF could not be opened; the file may be corrupted.") from exc

    warnings: list[str] = []
    try:
        if doc.needs_pass:
            raise ValidationError("Encrypted PDFs are not supported.")
        page_count = doc.page_count
        if page_count == 0:
            raise ValidationError("PDF has no pages.")
        read_pages = min(page_count, max_pages)
        if page_count > max_pages:
            warnings.append(f"PDF has {page_count} pages; only the first {max_pages} were processed.")

        parts: list[str] = []
        pages: list[ParsedPage] = []
        cursor = 0
        for index in range(read_pages):
            page = doc[index]
            raw_text = page.get_text("text", sort=True) or ""
            cleaned = clean_text(raw_text)
            if not cleaned:
                continue
            start = cursor
            parts.append(cleaned)
            parts.append("\n\n")
            cursor += len(cleaned) + 2
            pages.append(ParsedPage(number=index + 1, text=cleaned, start=start, end=start + len(cleaned)))
        full_text = "".join(parts).strip()

        meta = doc.metadata or {}
        title = _clean_pdf_metadata_title(meta.get("title")) or _heuristic_title(doc)
        authors = _split_metadata_authors(meta.get("author"))
        doi_match = DOI_RE.search(full_text[:3000]) if full_text else None
        doi = doi_match.group(0).rstrip(".").lower() if doi_match else None
    finally:
        doc.close()

    if not full_text:
        warnings.append("No extractable text found (the PDF may be scanned images; OCR is not included).")

    return ParsedDocument(
        full_text=full_text,
        pages=pages,
        page_count=page_count,
        title=title,
        authors=authors,
        doi=doi,
        warnings=warnings,
    )
