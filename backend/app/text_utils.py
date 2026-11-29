"""Small, dependency-free text helpers shared by ingestion, offline embeddings
and the offline question generator."""
from __future__ import annotations

import re

STOPWORDS = frozenset(
    """a about above after again against all also am an and any are as at be because been before being
    below between both but by can could did do does doing down during each either few for from further
    had has have having he her here hers herself him himself his how i if in into is it its itself just
    me more most my myself no nor not now of off on once only or other our ours ourselves out over own
    same she should so some such than that the their theirs them themselves then there these they this
    those through to too under until up very was we were what when where which while who whom why will
    with would you your yours yourself yourselves may might must shall within without upon per via
    use used using called known one two three first second also however thus therefore etc e.g i.e
    explain describe state define give write list name outline discuss compare marks mark question answer
    following briefly short note notes""".split()
)

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-']*[A-Za-z]|[A-Za-z]")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text)


def stem(word: str) -> str:
    """Very light suffix stripping so 'reactions' ~ 'reaction'. Not linguistics,
    just enough for the offline lexical embedder to match plurals/tenses."""
    w = word.lower()
    for suffix in ("ations", "ation", "ings", "ing", "edly", "ies", "ied", "ed", "es", "s"):
        if len(w) > len(suffix) + 3 and w.endswith(suffix):
            if suffix in ("ies", "ied"):
                return w[: -len(suffix)] + "y"
            return w[: -len(suffix)]
    return w


def content_tokens(text: str) -> list[str]:
    return [stem(w) for w in words(text) if w.lower() not in STOPWORDS and len(w) > 2]


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    return [s.strip() for s in _SENT_SPLIT_RE.split(text) if s.strip()]


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()
