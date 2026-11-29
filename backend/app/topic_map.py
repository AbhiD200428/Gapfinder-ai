"""Syllabus -> topic map, and past-paper questions -> topic weightage.

Pipeline
  1. Read every syllabus file line-by-line (syllabi are short; we use all of it,
     not top-k retrieval - you can't build a table of contents from 4 chunks).
  2. Parse topics/subtopics. Gemini if available (handles messy formats), with a
     regex parser as fallback and as a sanity check.
  3. Pull individual questions out of past papers.
  4. Embed each question and each topic profile; assign each question to the most
     similar topic (vector similarity). Count -> past_paper_frequency.
"""
from __future__ import annotations

import logging
import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db_models import Document, PastQuestion, QuizQuestion, Topic
from .ingestion import extract_lines
from .providers.embeddings import cosine, get_embedder
from .providers.llm import get_llm
from .schemas import LLMPastQuestions, LLMTopicMap
from .text_utils import content_tokens, normalize

log = logging.getLogger(__name__)

# ----------------------------- syllabus parsing -----------------------------

_SUB_PATTERNS = [
    re.compile(r"^\d{1,2}\.\d{1,2}(?:\.\d+)?[.)]?\s+(.+)$"),        # 1.2 Cell membrane
    re.compile(r"^[-•*▪◦●–]\s+(.+)$"),                               # - Cell membrane
    re.compile(r"^\(?[a-z][.)]\s+(.+)$"),                            # a) Cell membrane
]
_TOPIC_PATTERNS = [
    re.compile(r"^(?:unit|chapter|module|topic|section|part)\s*[\dIVXivx]+\s*[:.\-–—)]\s*(.+)$", re.I),
    re.compile(r"^#{1,3}\s+(.+)$"),
    re.compile(r"^\d{1,2}[.)]\s+(.+)$"),                              # 1. Cell Biology
]


def _clean_name(text: str) -> str:
    text = re.sub(r"\((?:\s*\d+\s*(?:hours?|hrs?|marks?|lectures?|periods?)\s*)\)", "", text, flags=re.I)
    return text.strip(" :-–—.\t")


def parse_syllabus_heuristic(lines: list[str]) -> list[dict]:
    topics: list[dict] = []
    for raw in lines:
        line = raw.strip()
        if not line or len(line) > 160:
            continue
        sub = next((m for p in _SUB_PATTERNS if (m := p.match(line))), None)
        if sub and topics:
            name = _clean_name(sub.group(1))
            if name:
                topics[-1]["subtopics"].append(name)
            continue
        top = next((m for p in _TOPIC_PATTERNS if (m := p.match(line))), None)
        if top:
            text = _clean_name(top.group(1))
            # "Photosynthesis: light reactions, Calvin cycle" -> inline subtopics
            name, _, rest = text.partition(":")
            subs = [_clean_name(s) for s in re.split(r",|;", rest) if _clean_name(s)] if rest else []
            if name.strip():
                topics.append({"name": name.strip(), "subtopics": subs})
    # de-duplicate by normalised name
    seen, unique = set(), []
    for t in topics:
        key = normalize(t["name"])
        if key not in seen:
            seen.add(key)
            unique.append(t)
    return unique[:40]


def parse_syllabus_llm(text: str) -> list[dict]:
    llm = get_llm()
    prompt = (
        "Below is the raw text of a course syllabus. Extract its structure as a list of main topics, "
        "each with its subtopics, in the order they appear. Use the syllabus's own wording for names. "
        "Do not add topics that are not in the text. Ignore administrative content (grading, dates, books).\n\n"
        f"SYLLABUS TEXT\n{text[:20000]}"
    )
    result = llm.generate_json(prompt, LLMTopicMap, temperature=0.0)
    syllabus_tokens = set(content_tokens(text))
    topics = []
    for t in result.topics:
        # Grounding check: a topic name sharing no words with the syllabus was invented.
        if set(content_tokens(t.name)) & syllabus_tokens:
            topics.append({"name": t.name.strip(), "subtopics": [s.strip() for s in t.subtopics if s.strip()]})
    return topics


# ----------------------------- past papers ---------------------------------

_Q_START = re.compile(r"^\s*(?:Q(?:uestion)?\.?\s*)?(\d{1,2})\s*[.):]\s*(.+)$", re.I)
_SUB_Q = re.compile(r"^\s*\(([a-h]|i{1,3}|iv|v|vi)\)\s*(.+)$", re.I)
_MARKS = re.compile(r"[\[(]\s*\d+\s*(?:marks?|m)\s*[\])]", re.I)
_NOISE = re.compile(r"^(section|part|time|maximum|max\.?|total|answer|instructions?|note|page)\b", re.I)


def extract_questions_heuristic(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    questions: list[list] = []  # [page, text]
    for page, line in lines:
        if _NOISE.match(line):
            continue
        m = _Q_START.match(line) or _SUB_Q.match(line)
        if m:
            questions.append([page, m.group(2).strip()])
        elif questions and not line.isupper():
            questions[-1][1] += " " + line.strip()  # wrapped continuation line
    out = []
    for page, text in questions:
        text = _MARKS.sub("", text).strip()
        if len(text) >= 15:
            out.append((page, text))
    return out


def extract_questions_llm(text: str) -> list[str]:
    llm = get_llm()
    prompt = (
        "Below is the text of an exam paper. List every individual question exactly as written "
        "(split sub-questions into separate items, drop mark allocations and instructions).\n\n"
        f"EXAM TEXT\n{text[:20000]}"
    )
    return [q.strip() for q in llm.generate_json(prompt, LLMPastQuestions, temperature=0.0).questions if q.strip()]


# ----------------------------- orchestration -------------------------------

def _topic_profile(user_id: int, t: Topic) -> str:
    """Topic name + subtopics + the study-material passages retrieved for it.

    Syllabus lines are short ("5.1 Glycolysis"); exam questions use the words of
    the notes ("pyruvate", "triose phosphate"). Adding the retrieved passages
    gives the topic the same vocabulary the questions use (query expansion).
    """
    from .rag_engine import retrieve  # local import avoids a cycle

    base = f"{t.name}. " + ". ".join(t.subtopics or [])
    passages = retrieve(user_id, base, k=3, apply_threshold=False)
    return base + "\n" + "\n".join(p.text for p in passages)


def build_topic_map(db: Session, user_id: int) -> dict:
    docs = db.scalars(select(Document).where(Document.user_id == user_id, Document.doc_type == "syllabus")).all()
    warnings: list[str] = []
    if not docs:
        return {"topics": 0, "warnings": ["Upload a syllabus first."]}

    lines = [ln for d in docs for _, ln in extract_lines(d.stored_path)]
    parsed: list[dict] = []
    method = "heuristic"
    if get_llm():
        try:
            parsed = parse_syllabus_llm("\n".join(lines))
            method = "llm"
        except Exception as exc:  # quota, network, schema error...
            log.warning("LLM syllabus parse failed, using heuristic: %s", exc)
            warnings.append("AI syllabus parsing failed; used rule-based parser.")
    if not parsed:
        parsed = parse_syllabus_heuristic(lines)
        method = "heuristic"
    if not parsed:
        return {"topics": 0, "warnings": ["Could not find any topics. Use numbered headings like '1. Topic' and '1.1 Subtopic'."]}

    # Upsert by name so existing quiz history stays attached.
    existing = {normalize(t.name): t for t in db.scalars(select(Topic).where(Topic.user_id == user_id)).all()}
    keep_ids = set()
    for i, item in enumerate(parsed):
        t = existing.get(normalize(item["name"]))
        if t is None:
            t = Topic(user_id=user_id, name=item["name"])
            db.add(t)
        t.subtopics = item["subtopics"]
        t.order_index = i
        t.active = True
        db.flush()
        keep_ids.add(t.id)
    for t in existing.values():
        if t.id not in keep_ids:
            has_history = db.scalar(select(QuizQuestion.id).where(QuizQuestion.topic_id == t.id).limit(1))
            if has_history:
                t.active = False
            else:
                db.delete(t)
    db.commit()

    mapping = map_past_questions(db, user_id)
    return {"topics": len(parsed), "method": method, "warnings": warnings, **mapping}


def map_past_questions(db: Session, user_id: int) -> dict:
    topics = db.scalars(select(Topic).where(Topic.user_id == user_id, Topic.active.is_(True))).all()
    papers = db.scalars(select(Document).where(Document.user_id == user_id, Document.doc_type == "past_paper")).all()
    db.execute(delete(PastQuestion).where(PastQuestion.user_id == user_id))
    for t in topics:
        t.past_paper_frequency = 0
    if not topics or not papers:
        db.commit()
        return {"past_questions": 0, "mapped": 0}

    extracted: list[tuple[int, int, str]] = []  # (doc_id, page, text)
    for paper in papers:
        lines = extract_lines(paper.stored_path)
        qs = extract_questions_heuristic(lines)
        if not qs and get_llm():
            try:
                qs = [(1, q) for q in extract_questions_llm("\n".join(l for _, l in lines))]
            except Exception as exc:
                log.warning("LLM question extraction failed: %s", exc)
        extracted += [(paper.id, p, q) for p, q in qs]

    emb = get_embedder()
    topic_vecs = emb.embed_documents([_topic_profile(user_id, t) for t in topics])
    mapped = 0
    for doc_id, page, text in extracted:
        qv = emb.embed_query(text)
        scores = [cosine(qv, tv) for tv in topic_vecs]
        best = max(range(len(topics)), key=lambda i: scores[i])
        ok = scores[best] >= emb.match_threshold
        db.add(PastQuestion(
            user_id=user_id, document_id=doc_id, text=text, page=page,
            topic_id=topics[best].id if ok else None, match_score=round(scores[best], 4),
        ))
        if ok:
            topics[best].past_paper_frequency += 1
            mapped += 1
    db.commit()
    return {"past_questions": len(extracted), "mapped": mapped}


def topic_weightage(topics: list[Topic]) -> dict[int, float]:
    """Normalise frequency into a 1.0-2.0 multiplier. A topic never asked in past
    papers still matters (weight 1.0); the most-asked topic counts double."""
    max_f = max((t.past_paper_frequency for t in topics), default=0)
    return {t.id: 1.0 + (t.past_paper_frequency / max_f if max_f else 0.0) for t in topics}

