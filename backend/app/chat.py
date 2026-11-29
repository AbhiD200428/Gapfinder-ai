"""'Explain this topic' assistant. Same two-stage RAG as everything else:
retrieve first, and if nothing relevant comes back, refuse WITHOUT calling the LLM."""
from __future__ import annotations

import re

from .db_models import Topic
from .providers.llm import get_llm
from .rag_engine import generate_grounded_json, resolve_source, retrieve
from .schemas import ChatTurn, LLMChatAnswer
from .text_utils import content_tokens, split_sentences

NOT_COVERED = "Your uploaded material doesn't seem to cover this, so I won't guess. Try rephrasing, or upload notes that cover it."


def answer(user_id: int, question: str, topic: Topic | None, history: list[ChatTurn]) -> dict:
    query = f"{topic.name}: {question}" if topic else question
    chunks = retrieve(user_id, query, k=5)  # STAGE A
    if not chunks:
        return {"answer": NOT_COVERED, "covered": False, "sources": [], "mode": "refused"}

    llm = get_llm()
    if llm:
        convo = "\n".join(f"{t.role}: {t.content}" for t in history[-4:]) or "(none)"
        task = f"""Explain the answer to a student's question using only the excerpts.
Earlier conversation (context only - NOT a source of facts):
{convo}

QUESTION: {question}

Write a clear explanation (under 200 words) for a student. Put [S#] after each claim.
If the excerpts don't answer the question, set covered=false and say the material doesn't cover it."""
        res = generate_grounded_json(task, chunks, LLMChatAnswer, temperature=0.3)  # STAGE B
        cited = set(res.source_indices) | {int(n) for n in re.findall(r"\[S(\d+)\]", res.answer)}
        sources = [{"index": i, **c.to_dict()} for i in sorted(cited) if (c := resolve_source(chunks, i))]
        if not res.covered:
            return {"answer": res.answer or NOT_COVERED, "covered": False, "sources": [], "mode": "llm"}
        return {"answer": res.answer, "covered": True, "sources": sources, "mode": "llm"}

    # Offline: extractive answer - the most relevant sentences, quoted with sources.
    q_tokens = set(content_tokens(question)) | (set(content_tokens(topic.name)) if topic else set())
    scored = []
    for i, c in enumerate(chunks, start=1):
        for s in split_sentences(c.text):
            overlap = len(q_tokens & set(content_tokens(s)))
            if overlap:
                scored.append((overlap + c.score, i, s))
    scored.sort(key=lambda x: -x[0])
    picked, seen = [], set()
    for item in scored:  # overlapping chunks share sentences; quote each once
        if item[2] not in seen:
            seen.add(item[2])
            picked.append(item)
        if len(picked) == 3:
            break
    if not picked:
        return {"answer": NOT_COVERED, "covered": False, "sources": [], "mode": "offline"}
    used = sorted({i for _, i, _ in picked})
    text = "Offline mode (no AI key) - here's what your material says:\n\n" + "\n".join(f"• {s} [S{i}]" for _, i, s in picked)
    return {
        "answer": text, "covered": True, "mode": "offline",
        "sources": [{"index": i, **chunks[i - 1].to_dict()} for i in used],
    }
