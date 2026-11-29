"""Embedding providers.

GeminiEmbedder  - real semantic embeddings (needs GEMINI_API_KEY).
HashingEmbedder - offline, deterministic, lexical "embeddings" via the hashing
                  trick. Not semantic, but good enough to demo the pipeline with
                  zero setup and zero cost. Swap is a one-line config change.
"""
from __future__ import annotations

import hashlib
import logging
from functools import lru_cache

import numpy as np

from ..config import settings
from ..text_utils import content_tokens

log = logging.getLogger(__name__)


class HashingEmbedder:
    name = "hashing-v1"
    # Cosine scores from lexical vectors are low in absolute terms; these
    # thresholds were tuned on the sample data.
    min_relevance = 0.08
    match_threshold = 0.05

    def __init__(self, dim: int = 1024):
        self.dim = dim

    def _index(self, token: str) -> tuple[int, float]:
        # NOTE: Python's built-in hash() is randomised per process, so it would
        # give different vectors after every restart. md5 is stable.
        h = int(hashlib.md5(token.encode()).hexdigest(), 16)
        return h % self.dim, (1.0 if (h >> 64) & 1 else -1.0)

    def _embed(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        toks = content_tokens(text)
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]  # unigrams + bigrams
        counts: dict[str, int] = {}
        for f in feats:
            counts[f] = counts.get(f, 0) + 1
        for f, c in counts.items():
            idx, sign = self._index(f)
            vec[idx] += sign * (1.0 + np.log(c))  # sublinear tf: repeats matter, but less
        norm = np.linalg.norm(vec)
        return (vec / norm).tolist() if norm else vec.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class GeminiEmbedder:
    min_relevance = 0.45
    match_threshold = 0.45

    def __init__(self, api_key: str, model: str, dim: int):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.dim = dim
        self.name = model.replace("/", "-")

    def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        from google.genai import types

        out: list[list[float]] = []
        for i in range(0, len(texts), 100):  # API batch limit
            resp = self.client.models.embed_content(
                model=self.model,
                contents=texts[i : i + 100],
                config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=self.dim),
            )
            for e in resp.embeddings:
                v = np.asarray(e.values, dtype=np.float32)
                n = np.linalg.norm(v)  # truncated dims are not pre-normalised
                out.append((v / n).tolist() if n else v.tolist())
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]


@lru_cache(maxsize=1)
def get_embedder():
    use_gemini = settings.llm_provider == "gemini" or (
        settings.llm_provider == "auto" and settings.gemini_api_key
    )
    if use_gemini:
        if not settings.gemini_api_key:
            raise RuntimeError("LLM_PROVIDER=gemini but GEMINI_API_KEY is not set")
        log.info("Embeddings: Gemini (%s)", settings.gemini_embedding_model)
        return GeminiEmbedder(settings.gemini_api_key, settings.gemini_embedding_model, settings.embedding_dim)
    log.info("Embeddings: offline hashing embedder")
    return HashingEmbedder()


def cosine(a: list[float], b: list[float]) -> float:
    va, vb = np.asarray(a), np.asarray(b)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    return float(va @ vb / denom) if denom else 0.0
