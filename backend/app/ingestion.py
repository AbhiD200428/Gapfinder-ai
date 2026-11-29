"""Document ingestion: extract text -> detect section headings -> chunk with metadata.

Every chunk carries (filename, doc_type, page, section). That metadata is what
makes honest citations possible later: the citation shown to the student is
read from here, never typed by the LLM.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz  # PyMuPDF

from .config import settings
from .text_utils import split_sentences

DOC_TYPES = ("syllabus", "material", "past_paper")


@dataclass
class Page:
    number: int
    paragraphs: list[str] = field(default_factory=list)


@dataclass
class Chunk:
    text: str
    filename: str
    doc_type: str
    page: int
    section: str
    chunk_index: int
    document_id: int = 0

    @property
    def metadata(self) -> dict:
        return {
            "document_id": self.document_id,
            "filename": self.filename,
            "doc_type": self.doc_type,
            "page": self.page,
            "section": self.section,
            "chunk_index": self.chunk_index,
        }


# --------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------

def _clean_block(text: str) -> str:
    text = re.sub(r"-\n(?=[a-z])", "", text)  # re-join hyphenated line breaks
    text = re.sub(r"\s*\n\s*", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def extract_pages(path: str | Path) -> list[Page]:
    """Return paragraphs per page. PDFs use PyMuPDF text blocks (which map
    closely to paragraphs); .txt/.md files split on blank lines and treat a
    form-feed character as a page break."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        pages: list[Page] = []
        with fitz.open(path) as doc:
            for i, pdf_page in enumerate(doc):
                blocks = pdf_page.get_text("blocks", sort=True)
                paras = [_clean_block(b[4]) for b in blocks if b[6] == 0]  # type 0 = text
                pages.append(Page(i + 1, [p for p in paras if p]))
        return pages

    raw = path.read_text(encoding="utf-8", errors="replace")
    pages = []
    for i, page_text in enumerate(raw.split("\f")):
        # Paragraphs = blank-line separated blocks, but heading lines are kept
        # separate even when no blank line follows them.
        split_paras: list[str] = []
        for block in re.split(r"\n\s*\n", page_text):
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            buf: list[str] = []
            for ln in lines:
                if looks_like_heading(ln):
                    if buf:
                        split_paras.append(_clean_block("\n".join(buf)))
                        buf = []
                    split_paras.append(ln.lstrip("# ").strip())
                else:
                    buf.append(ln)
            if buf:
                split_paras.append(_clean_block("\n".join(buf)))
        pages.append(Page(i + 1, [p for p in split_paras if p]))
    return pages


def extract_lines(path: str | Path) -> list[tuple[int, str]]:
    """Raw (page, line) pairs. Syllabus and past-paper parsing needs line
    structure (numbering, bullets) that paragraph-merging would destroy."""
    path = Path(path)
    out: list[tuple[int, str]] = []
    if path.suffix.lower() == ".pdf":
        with fitz.open(path) as doc:
            for i, pdf_page in enumerate(doc):
                for ln in pdf_page.get_text("text", sort=True).splitlines():
                    if ln.strip():
                        out.append((i + 1, ln.strip()))
        return out
    raw = path.read_text(encoding="utf-8", errors="replace")
    for i, page_text in enumerate(raw.split("\f")):
        for ln in page_text.splitlines():
            if ln.strip():
                out.append((i + 1, ln.strip()))
    return out


# --------------------------------------------------------------------------
# Heading detection (heuristic, works for most school/college notes)
# --------------------------------------------------------------------------

_HEADING_PATTERNS = [
    re.compile(r"^#{1,6}\s+\S"),                                            # markdown
    re.compile(r"^(chapter|unit|section|module|part|topic)\s+[\dIVXivx]+\b", re.I),
    re.compile(r"^\d+(\.\d+){0,3}[.)]?\s+[A-Z][^.?!:]*$"),                  # 3.2 Light Reactions
]


def looks_like_heading(line: str) -> bool:
    line = line.strip()
    if not (2 < len(line) <= 80) or line.endswith((".", "?", ",", ";")):
        return False
    if any(p.match(line) for p in _HEADING_PATTERNS):
        return len(line.split()) <= 10
    letters = [c for c in line if c.isalpha()]
    if len(letters) >= 4 and all(c.isupper() for c in letters) and len(line.split()) <= 8:
        return True  # ALL CAPS HEADING
    return False


# --------------------------------------------------------------------------
# Chunking
# --------------------------------------------------------------------------

def chunk_pages(
    pages: list[Page],
    filename: str,
    doc_type: str,
    document_id: int = 0,
    size: int | None = None,
    overlap: int | None = None,
) -> list[Chunk]:
    """Sentence-aware chunking.

    - never cuts mid-sentence (naive `text[i:i+600]` slicing does)
    - starts a new chunk at every heading, so a chunk belongs to one section
    - carries ~`overlap` characters of trailing sentences into the next chunk
      so a fact split across a boundary is still retrievable
    """
    size = size or settings.chunk_size
    overlap = overlap or settings.chunk_overlap
    chunks: list[Chunk] = []
    section = ""
    buf: list[str] = []
    buf_page = 1

    def flush(page_no: int) -> None:
        nonlocal buf
        text = " ".join(buf).strip()
        if len(text) >= 40:  # skip crumbs like page numbers
            chunks.append(Chunk(text, filename, doc_type, page_no, section, len(chunks), document_id))
        # keep a tail for overlap
        tail: list[str] = []
        total = 0
        for sent in reversed(buf):
            if total + len(sent) > overlap:
                break
            tail.insert(0, sent)
            total += len(sent)
        buf = tail

    for page in pages:
        for para in page.paragraphs:
            if looks_like_heading(para):
                if buf:
                    flush(buf_page)
                buf = []  # no overlap across sections
                section = para.lstrip("# ").strip()
                continue
            for sent in split_sentences(para) or [para]:
                if not buf:
                    buf_page = page.number
                if sum(len(s) + 1 for s in buf) + len(sent) > size and buf:
                    flush(buf_page)
                    buf_page = page.number
                buf.append(sent)
        # chunk citation should point at the page where it *starts*; we let a
        # chunk run over a page break rather than produce tiny fragments.
    if buf:
        flush(buf_page)
    # The final flush leaves an overlap tail in buf; that's fine, it's discarded.
    return chunks


def ingest_file(path: str | Path, filename: str, doc_type: str, document_id: int) -> tuple[list[Chunk], int]:
    if doc_type not in DOC_TYPES:
        raise ValueError(f"doc_type must be one of {DOC_TYPES}")
    pages = extract_pages(path)
    chunks = chunk_pages(pages, filename, doc_type, document_id)
    return chunks, len(pages)
