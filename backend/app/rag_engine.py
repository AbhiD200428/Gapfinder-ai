"""The RAG core. Two stages, deliberately kept in separate functions.

STAGE A - retrieve():   deterministic vector search over the student's own files.
                        No LLM is involved. Output: RetrievedChunk objects that
                        carry the text *and* the citation metadata.

STAGE B - generate_*(): the LLM receives ONLY the chunks from stage A, numbered
                        [S1], [S2]... It never sees a search box, so it cannot go
                        and fetch anything else. It refers to sources by number;
                        we turn the number back into "file, page, section" using
                        stage-A metadata. The model therefore cannot invent a
                        citation - an out-of-range number is simply rejected.

Every AI feature (quiz, grading, chat) goes through these two functions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TypeVar

from pydantic import BaseModel

from . import vector_store
from .config import settings
from .providers.embeddings import get_embedder
from .providers.llm import get_llm

T = TypeVar("T", bound=BaseModel)


@dataclass
class RetrievedChunk:
    id: str
    text: str
    filename: str
    doc_type: str
    page: int
    section: str
    score: float

    @property
    def citation(self) -> str:
        sec = f", §{self.section}" if self.section else ""
        return f"{self.filename}, page {self.page}{sec}"

    def to_dict(self) -> dict:
        return {**asdict(self), "citation": self.citation}


# --------------------------------------------------------------------------
# STAGE A: Retrieval (no generation here)
# --------------------------------------------------------------------------

def retrieve(
    user_id: int,
    query: str,
    k: int | None = None,
    doc_types: tuple[str, ...] = ("material",),
    apply_threshold: bool = True,
) -> list[RetrievedChunk]:
    hits = vector_store.query(user_id, query, k or settings.retrieval_top_k, list(doc_types))
    chunks = [
        RetrievedChunk(
            id=h["id"],
            text=h["text"],
            filename=h["metadata"]["filename"],
            doc_type=h["metadata"]["doc_type"],
            page=int(h["metadata"]["page"]),
            section=h["metadata"].get("section", ""),
            score=h["score"],
        )
        for h in hits
    ]
    if apply_threshold:
        # Below this similarity the "best match" is usually unrelated text.
        # Passing it to the LLM invites a confident answer from nothing.
        chunks = [c for c in chunks if c.score >= get_embedder().min_relevance]
    return chunks


# --------------------------------------------------------------------------
# STAGE B: Generation (only ever sees stage-A output)
# --------------------------------------------------------------------------

GROUNDING_RULES = """STRICT RULES
1. Use ONLY the numbered source excerpts below. Do not use outside knowledge, even if you know more.
2. If the excerpts do not contain what is needed, say the material does not cover it. Never guess.
3. Refer to sources only by their number (e.g. [S2] or source_index=2). Never write file names or page numbers yourself.
"""


def build_context(chunks: list[RetrievedChunk]) -> str:
    return "\n\n".join(f"[S{i}] (from {c.citation})\n{c.text}" for i, c in enumerate(chunks, start=1))


def generate_grounded_json(task: str, chunks: list[RetrievedChunk], schema: type[T], temperature: float = 0.2) -> T:
    llm = get_llm()
    if llm is None:
        raise RuntimeError("generate_grounded_json called in offline mode")
    prompt = f"{task}\n\n{GROUNDING_RULES}\nSOURCE EXCERPTS\n{build_context(chunks)}"
    return llm.generate_json(prompt, schema, temperature=temperature)


def resolve_source(chunks: list[RetrievedChunk], source_index: int) -> RetrievedChunk | None:
    """Map the model's 1-based [S#] reference back to real metadata."""
    if 1 <= source_index <= len(chunks):
        return chunks[source_index - 1]
    return None
