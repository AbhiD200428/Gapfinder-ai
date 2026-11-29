"""Diagnostic quiz generation and answer grading.

Generation per topic:
    retrieve(topic)  ->  chunks            (STAGE A, rag_engine)
    LLM(chunks)      ->  questions         (STAGE B, Gemini)   or
    cloze(chunks)    ->  questions         (offline fallback, no LLM)

Each saved question stores the exact excerpt it came from. Grading later
uses that stored excerpt as its context, so the grader sees the same
evidence the question was written from.
"""
from __future__ import annotations

import logging
import math
import random
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import vector_store
from .db_models import Quiz, QuizQuestion, Topic, TopicResult
from .providers.llm import get_llm, provider_name
from .rag_engine import RetrievedChunk, generate_grounded_json, resolve_source, retrieve
from .schemas import LLMEvaluation, LLMQuestionSet
from .text_utils import STOPWORDS, content_tokens, normalize, split_sentences

log = logging.getLogger(__name__)


def topic_query(t: Topic) -> str:
    return f"{t.name}: " + ", ".join(t.subtopics or [])


# ---------------------------------------------------------------------------
# Generation - LLM path (STAGE B)
# ---------------------------------------------------------------------------

def _llm_questions(topic: Topic, chunks: list[RetrievedChunk], n: int) -> list[dict]:
    task = f"""You are writing a DIAGNOSTIC quiz. Create {n} questions on the topic "{topic.name}"
(subtopics: {", ".join(topic.subtopics) or "n/a"}).

Goal: reveal whether the student understands the idea, not whether they can spot a phrase.
- Mostly multiple choice ("mcq") with exactly 4 options and one correct option.
- At most one short-answer question ("short") with a 1-3 sentence model answer.
- Wrong options should be plausible misconceptions but clearly wrong according to the sources.
- Each question must be answerable from ONE excerpt; put that excerpt's number in source_index.
- Cover different subtopics where the excerpts allow."""
    result = generate_grounded_json(task, chunks, LLMQuestionSet, temperature=0.4)

    out = []
    for q in result.questions[:n]:
        src = resolve_source(chunks, q.source_index)
        if src is None:
            log.info("Dropped question with invalid source_index=%s", q.source_index)
            continue
        qtype = "short" if q.type.strip().lower().startswith("short") else "mcq"
        if qtype == "mcq":
            opts = [o.strip() for o in q.options if o.strip()]
            match = next((o for o in opts if normalize(o) == normalize(q.correct_answer)), None)
            if len(opts) != 4 or match is None or len({normalize(o) for o in opts}) != 4:
                log.info("Dropped malformed MCQ: %s", q.question[:60])
                continue
            correct = match
        else:
            opts, correct = [], q.correct_answer.strip()
        out.append(dict(
            qtype=qtype, question=q.question.strip(), options=opts, correct_answer=correct,
            explanation=q.explanation.strip(), concept=q.concept.strip()[:120], source=src,
            generated_by=provider_name(),
        ))
    return out


# ---------------------------------------------------------------------------
# Generation - offline path (no LLM): cloze questions from the excerpts
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z\-]+")
# Frequent words that are never good blanks or distractors.
_GENERIC = frozenset("""
    about across after again along always another around become becomes before being below
    follows stops binds increases decreases works acts uses forms combines enters leaves occurs
    between called cannot change changes common contain contains could different during either
    enough every example found further given greater higher however important include includes
    inside instead larger large later level lower makes making means might moves needs number
    often other others outside particular passes place point possible present process produce
    produces product proposed provide region release released result shape since slightly small
    smaller something still structure support takes their there these those three through towards
    under until usually using various where whether which while whole within without would
""".split())


def _ok_word(w: str) -> bool:
    return (w not in STOPWORDS and w not in _GENERIC and len(w) >= 4
            and not w.endswith(("ly", "ing")) and not (w.endswith("ed") and len(w) < 9))


def _bigrams(text: str) -> list[str]:
    out = []
    for seg in re.split(r"[.,;:()!?]", text):  # a phrase never spans punctuation
        toks = [t.lower() for t in _TOKEN_RE.findall(seg)]
        out += [f"{a} {b}" for a, b in zip(toks, toks[1:]) if _ok_word(a) and _ok_word(b)]
    return out


def _terms(text: str) -> list[str]:
    uni = [t.lower() for t in _TOKEN_RE.findall(text) if len(t) >= 5 and _ok_word(t.lower())]
    return uni + _bigrams(text)


class TermBank:
    """Statistics over all study material. A "key term" is a word or two-word
    phrase that recurs across passages (real terminology repeats; filler
    doesn't) or that appears in the syllabus itself."""

    def __init__(self, texts: list[str], syllabus_vocab: set[str]):
        # Count over unique sentences: chunk overlap repeats sentences, which
        # would make a one-off phrase look like recurring terminology.
        sentences = {s for t in texts for s in split_sentences(t)}
        self.n = max(len(sentences), 1)
        self.df: Counter = Counter()
        for sent in sentences:
            self.df.update(set(_bigrams(sent)))
        # A word only counts on its own where it isn't part of a recurring
        # phrase: "chain" inside "electron transport chain" is not a term.
        for sent in sentences:
            low = sent.lower()
            for b in set(_bigrams(sent)):
                if self.df[b] >= 2:
                    low = low.replace(b, " ")
            self.df.update({t.lower() for t in _TOKEN_RE.findall(low) if len(t) >= 5 and _ok_word(t.lower())})
        self.vocab = syllabus_vocab

    def is_key(self, term: str) -> bool:
        stems = set(content_tokens(term))
        in_syllabus = bool(stems) and stems <= self.vocab
        if " " in term:
            return self.df[term] >= 2 or in_syllabus
        return self.df[term] >= 2 or (in_syllabus and self.df[term] >= 1)

    def idf(self, term: str) -> float:
        return math.log((1 + self.n) / (1 + self.df[term])) + 1

    def distractors(self, answer: str, sentence: str, topic_terms: Counter, rng: random.Random, k: int = 3) -> list[str]:
        is_bigram = " " in answer
        sent = sentence.lower()
        ans_stems = set(content_tokens(answer))

        def usable(t: str) -> bool:
            return ((" " in t) == is_bigram and t not in sent and self.is_key(t)
                    and not (set(content_tokens(t)) & ans_stems)
                    and t[:5] != answer.lower()[:5])  # 'nuclear' vs 'nucleus' is a giveaway

        # Same-topic terms first: they're the plausible wrong answers.
        local = [t for t, _ in topic_terms.most_common() if usable(t)][:10]
        global_ = [t for t, _ in self.df.most_common(300) if usable(t) and t not in local]
        global_.sort(key=lambda t: abs(len(t) - len(answer)))
        rng.shuffle(local)
        picks: list[str] = []
        for t in local + global_[:12]:
            if all(not (set(content_tokens(t)) & set(content_tokens(p))) for p in picks):
                picks.append(t)
            if len(picks) == k:
                break
        return picks


def _offline_questions(topic: Topic, chunks: list[RetrievedChunk], n: int, bank: TermBank, rng: random.Random) -> list[dict]:
    topic_tf: Counter = Counter()
    for c in chunks:
        topic_tf.update(_terms(c.text))
    name_tokens = set(content_tokens(topic.name))

    candidates = []
    for c in chunks:
        for sent in split_sentences(c.text):
            if not 50 <= len(sent) <= 260 or "?" in sent:
                continue
            best, best_score = None, 0.0
            for term in set(_terms(sent)):
                if not bank.is_key(term) or sent.lower().count(term) != 1:
                    continue  # blanking one of two occurrences gives the answer away
                score = topic_tf[term] * bank.idf(term) * (1.5 if " " in term else 1.0)
                if set(content_tokens(term)) <= name_tokens:
                    score *= 0.3  # blanking the topic's own name is too easy
                if score > best_score:
                    best, best_score = term, score
            if best:
                candidates.append((best_score + rng.random() * 0.5, sent, best, c))

    candidates.sort(key=lambda x: -x[0])
    out, used_terms, used_sents = [], set(), set()
    for _score, sent, term, chunk in candidates:
        if term in used_terms or sent in used_sents:
            continue
        distractors = bank.distractors(term, sent, topic_tf, rng)
        if len(distractors) < 3:
            continue
        m = re.search(re.escape(term), sent, re.I)
        answer = sent[m.start():m.end()]
        blanked = sent[: m.start()] + "_____" + sent[m.end():]
        options = [answer] + distractors
        rng.shuffle(options)
        out.append(dict(
            qtype="mcq",
            question=f"Fill in the blank: {blanked}",
            options=options,
            correct_answer=answer,
            explanation=f'Your material states: "{sent}"',
            concept=answer.lower(),
            source=chunk,
            generated_by="offline",
        ))
        used_terms.add(term)
        used_sents.add(sent)
        if len(out) == n:
            break
    return out


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def _weak_topic_ids(db: Session, user_id: int) -> set[int]:
    latest: dict[int, TopicResult] = {}
    for r in db.scalars(select(TopicResult).where(TopicResult.user_id == user_id).order_by(TopicResult.id)).all():
        latest[r.topic_id] = r
    return {tid for tid, r in latest.items() if r.status != "Strong"}


def generate_quiz(db: Session, user_id: int, topic_ids: list[int] | None, per_topic: int, focus: str) -> tuple[Quiz, list[str]]:
    q = select(Topic).where(Topic.user_id == user_id, Topic.active.is_(True)).order_by(Topic.order_index)
    topics = db.scalars(q).all()
    if topic_ids:
        topics = [t for t in topics if t.id in set(topic_ids)]
    if focus == "weak":
        weak = _weak_topic_ids(db, user_id)
        tested = {r.topic_id for r in db.scalars(select(TopicResult).where(TopicResult.user_id == user_id)).all()}
        # weak/medium topics + anything never tested
        topics = [t for t in topics if t.id in weak or t.id not in tested] or topics
    if not topics:
        raise ValueError("No topics yet. Upload a syllabus to build the topic map.")

    warnings: list[str] = []
    # STAGE A for every topic (cheap, local, deterministic)
    retrieved = {t.id: retrieve(user_id, topic_query(t)) for t in topics}
    for t in topics:
        if not retrieved[t.id]:
            warnings.append(f"Skipped '{t.name}': nothing in your study material matches this topic.")

    llm = get_llm()
    generated: dict[int, list[dict]] = {}
    todo = [t for t in topics if retrieved[t.id]]

    if llm:
        def work(t: Topic):
            try:
                return t.id, _llm_questions(t, retrieved[t.id], per_topic), None
            except Exception as exc:
                return t.id, [], exc
        with ThreadPoolExecutor(max_workers=4) as pool:
            for tid, qs, err in pool.map(work, todo):
                generated[tid] = qs
                if err:
                    log.warning("LLM generation failed for topic %s: %s", tid, err)

    # Offline generation, also used as a per-topic fallback if the LLM failed.
    missing = [t for t in todo if not generated.get(t.id)]
    if missing:
        if llm:
            warnings.append(f"AI generation failed for {len(missing)} topic(s); used offline questions instead.")
        all_topics = db.scalars(select(Topic).where(Topic.user_id == user_id)).all()
        vocab = {w for t in all_topics for w in content_tokens(t.name + " " + " ".join(t.subtopics or []))}
        bank = TermBank([c["text"] for c in vector_store.get_all(user_id, "material")], vocab)
        rng = random.Random()
        for t in missing:
            generated[t.id] = _offline_questions(t, retrieved[t.id], per_topic, bank, rng)

    quiz = Quiz(user_id=user_id, title=f"Diagnostic quiz ({len(todo)} topics)", generated_by=provider_name())
    db.add(quiz)
    db.flush()
    order = 0
    for t in todo:
        for item in generated.get(t.id, []):
            src: RetrievedChunk = item.pop("source")
            db.add(QuizQuestion(
                quiz_id=quiz.id, topic_id=t.id, order_index=order,
                source_filename=src.filename, source_page=src.page, source_section=src.section,
                source_excerpt=src.text, retrieval_score=src.score, **item,
            ))
            order += 1
    if order == 0:
        db.rollback()
        raise ValueError("Could not generate any questions. Upload study material that covers your syllabus topics.")
    db.commit()
    db.refresh(quiz)
    return quiz, warnings


# ---------------------------------------------------------------------------
# Grading
# ---------------------------------------------------------------------------

def _citation(q: QuizQuestion) -> str:
    sec = f", §{q.source_section}" if q.source_section else ""
    return f"{q.source_filename}, page {q.source_page}{sec}"


def grade(q: QuizQuestion, response: str) -> tuple[float, bool, str]:
    response = (response or "").strip()
    if not response:
        return 0.0, False, f"Not answered. Correct answer: {q.correct_answer}. {q.explanation} (Source: {_citation(q)})"

    if q.qtype == "mcq":
        # Deterministic: no reason to ask an LLM whether two strings match.
        ok = normalize(response) == normalize(q.correct_answer)
        lead = "Correct." if ok else f'Incorrect. You chose "{response}"; the answer is "{q.correct_answer}".'
        return (1.0 if ok else 0.0), ok, f"{lead} {q.explanation} (Source: {_citation(q)})"

    # Short answer
    llm = get_llm()
    if llm:
        try:
            # STAGE B again, with the question's stored excerpt as the only context.
            src = RetrievedChunk("stored", q.source_excerpt, q.source_filename, "material", q.source_page, q.source_section, 1.0)
            task = f"""Grade a student's short answer using ONLY the source excerpt.
QUESTION: {q.question}
REFERENCE ANSWER: {q.correct_answer}
STUDENT ANSWER: {response}
Score 1.0 if it captures the key idea in the source, 0.5 if partly right, 0.0 if wrong.
Feedback: 1-3 sentences saying what was right and what was missing or wrong, citing [S1]."""
            ev = generate_grounded_json(task, [src], LLMEvaluation, temperature=0.0)
            score = max(0.0, min(1.0, float(ev.score)))
            return score, score >= 0.75, f"{ev.feedback.replace('[S1]', '(' + _citation(q) + ')')}"
        except Exception as exc:
            log.warning("LLM grading failed, using keyword overlap: %s", exc)

    ref = set(content_tokens(q.correct_answer))
    got = set(content_tokens(response))
    ratio = len(ref & got) / len(ref) if ref else 0.0
    score = 1.0 if ratio >= 0.6 else 0.5 if ratio >= 0.3 else 0.0
    missing = [w for w in content_tokens(q.correct_answer) if w not in got][:5]
    note = f" Key ideas missing: {', '.join(dict.fromkeys(missing))}." if missing and score < 1 else ""
    return score, score >= 0.75, f"Model answer: {q.correct_answer}.{note} (Source: {_citation(q)})"
