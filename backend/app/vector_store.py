"""Thin wrapper over ChromaDB.

One collection per (user, embedding model). Including the model name matters:
vectors from different embedders live in different spaces (and dimensions),
so switching from offline to Gemini must not mix them.
"""
from __future__ import annotations

from functools import lru_cache

import chromadb

from .config import settings
from .ingestion import Chunk
from .providers.embeddings import get_embedder


@lru_cache(maxsize=1)
def _client() -> chromadb.ClientAPI:
    settings.chroma_dir.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(settings.chroma_dir))


def _collection(user_id: int):
    emb = get_embedder()
    # We always pass vectors ourselves, so Chroma never needs its own model.
    return _client().get_or_create_collection(
        name=f"user_{user_id}_{emb.name}",
        embedding_function=None,
        metadata={"hnsw:space": "cosine"},
    )


def add_chunks(user_id: int, chunks: list[Chunk]) -> None:
    if not chunks:
        return
    col = _collection(user_id)
    vectors = get_embedder().embed_documents([c.text for c in chunks])
    col.upsert(
        ids=[f"doc{c.document_id}_chunk{c.chunk_index}" for c in chunks],
        embeddings=vectors,
        documents=[c.text for c in chunks],
        metadatas=[c.metadata for c in chunks],
    )


def query(user_id: int, text: str, k: int, doc_types: list[str] | None = None) -> list[dict]:
    col = _collection(user_id)
    if col.count() == 0:
        return []
    where = {"doc_type": {"$in": doc_types}} if doc_types else None
    res = col.query(
        query_embeddings=[get_embedder().embed_query(text)],
        n_results=k,
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    out = []
    for cid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
        out.append({"id": cid, "text": doc, "metadata": meta, "score": round(1.0 - float(dist), 4)})
    return out


def get_all(user_id: int, doc_type: str) -> list[dict]:
    col = _collection(user_id)
    if col.count() == 0:
        return []
    res = col.get(where={"doc_type": doc_type}, include=["documents", "metadatas"])
    items = [{"id": i, "text": d, "metadata": m} for i, d, m in zip(res["ids"], res["documents"], res["metadatas"])]
    items.sort(key=lambda x: (x["metadata"]["document_id"], x["metadata"]["chunk_index"]))
    return items


def delete_document(user_id: int, document_id: int) -> None:
    _collection(user_id).delete(where={"document_id": document_id})
