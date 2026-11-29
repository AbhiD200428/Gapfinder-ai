"""Turning answers into a diagnosis: grading an attempt, per-topic results,
the Weak / Medium / Strong gap report, and the reasons behind each status.

Numbers (accuracy, thresholds, priority) are computed in plain Python so
they're reproducible and testable. The LLM is used only for the part that
is genuinely language: summarising *why* a topic is weak in one sentence.
"""
from __future__ import annotations

import json
import logging
import math
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .db_models import Answer, Quiz, QuizAttempt, Topic, TopicResult, User
from .providers.llm import get_llm
from .quiz import grade
from .schemas import LLMReasons
from .topic_map import topic_weightage

log = logging.getLogger(__name__)

STATUS_ORDER = {"Weak": 0, "Untested": 1, "Medium": 2, "Strong": 3}


def classify(accuracy: float) -> str:
    if accuracy < settings.weak_below:
        return "Weak"
    if accuracy < settings.strong_from:
        return "Medium"
    return "Strong"


def priority(accuracy: float, weightage: float) -> float:
    """Priority = knowledge deficit x exam importance. Higher = study first."""
    return round((1.0 - accuracy) * weightage, 3)


def confidence(n_questions: int) -> str:
    # 2 questions can't tell "weak" from "unlucky". Say so instead of hiding it.
    return "low" if n_questions < 3 else "medium" if n_questions < 6 else "high"


# ---------------------------------------------------------------------------
# Reasons
# ---------------------------------------------------------------------------

def _template_reason(name: str, status: str, n: int, wrong: int, concepts: list[str]) -> str:
    right = n - wrong
    c = ", ".join(concepts[:3])
    if status == "Weak":
        return f"Missed {wrong} of {n} questions on {name}" + (f", mostly about {c}." if c else ".")
    if status == "Medium":
        return f"Got {right} of {n} right on {name}" + (f"; slipped on {c}." if c else ".")
    return f"Answered {right} of {n} correctly on {name}" + (f" (one slip on {c})." if c else ".")


def _llm_reasons(groups: dict[int, dict]) -> dict[int, str]:
    payload = [
        {
            "topic_id": tid, "topic": g["name"], "status": g["status"],
            "correct": g["n"] - g["wrong"], "total": g["n"],
            "mistakes": [
                {"question": m["question"], "concept": m["concept"], "student_answer": m["response"], "correct_answer": m["correct"]}
                for m in g["mistakes"]
            ],
        }
        for tid, g in groups.items()
    ]
    prompt = (
        "For each topic below, write ONE sentence (max 30 words) diagnosing the student's performance. "
        "State the score (e.g. 'Missed 3 of 4') and name the specific concepts behind the mistakes, "
        "using only the data given. If there were no mistakes, say what they got right. No advice, no outside facts.\n\n"
        f"DATA\n{json.dumps(payload, indent=1)}"
    )
    out = get_llm().generate_json(prompt, LLMReasons, temperature=0.2)
    return {r.topic_id: r.reason.strip() for r in out.reasons if r.topic_id in groups and r.reason.strip()}


# ---------------------------------------------------------------------------
# Submitting an attempt
# ---------------------------------------------------------------------------

def submit_attempt(db: Session, user: User, quiz: Quiz, responses: dict[int, str]) -> QuizAttempt:
    n_prev = db.scalar(select(func.count(QuizAttempt.id)).where(QuizAttempt.user_id == user.id)) or 0
    attempt = QuizAttempt(user_id=user.id, quiz_id=quiz.id, attempt_number=n_prev + 1, score_pct=0.0)
    db.add(attempt)
    db.flush()

    topics = {t.id: t for t in db.scalars(select(Topic).where(Topic.user_id == user.id)).all()}
    groups: dict[int, dict] = defaultdict(lambda: {"earned": 0.0, "n": 0, "wrong": 0, "mistakes": []})
    total = 0.0
    for q in quiz.questions:
        resp = responses.get(q.id, "")
        score, ok, feedback = grade(q, resp)
        db.add(Answer(attempt_id=attempt.id, question_id=q.id, response=resp, score=score, is_correct=ok, feedback=feedback))
        g = groups[q.topic_id]
        g["name"] = topics[q.topic_id].name
        g["earned"] += score
        g["n"] += 1
        total += score
        if not ok:
            g["wrong"] += 1
            g["mistakes"].append({"question": q.question, "concept": q.concept, "response": resp, "correct": q.correct_answer})

    attempt.score_pct = round(100 * total / max(len(quiz.questions), 1), 1)
    for g in groups.values():
        g["status"] = classify(g["earned"] / g["n"])

    reasons: dict[int, str] = {}
    if get_llm():
        try:
            reasons = _llm_reasons(groups)
        except Exception as exc:
            log.warning("LLM reasons failed, using templates: %s", exc)
    for tid, g in groups.items():
        concepts = list(dict.fromkeys(m["concept"] for m in g["mistakes"] if m["concept"]))
        db.add(TopicResult(
            attempt_id=attempt.id, user_id=user.id, topic_id=tid,
            earned=g["earned"], total=g["n"], accuracy=round(g["earned"] / g["n"], 4), status=g["status"],
            reason=reasons.get(tid) or _template_reason(g["name"], g["status"], g["n"], g["wrong"], concepts),
            missed_concepts=concepts,
        ))
    db.commit()
    db.refresh(attempt)
    return attempt


# ---------------------------------------------------------------------------
# Gap report
# ---------------------------------------------------------------------------

def gap_report(db: Session, user_id: int) -> dict:
    topics = db.scalars(
        select(Topic).where(Topic.user_id == user_id, Topic.active.is_(True)).order_by(Topic.order_index)
    ).all()
    weights = topic_weightage(topics)
    max_freq = max((t.past_paper_frequency for t in topics), default=0)

    rows = db.execute(
        select(TopicResult, QuizAttempt.attempt_number)
        .join(QuizAttempt, QuizAttempt.id == TopicResult.attempt_id)
        .where(TopicResult.user_id == user_id)
        .order_by(QuizAttempt.attempt_number)
    ).all()
    history: dict[int, list[tuple[TopicResult, int]]] = defaultdict(list)
    for tr, num in rows:
        history[tr.topic_id].append((tr, num))

    items = []
    for t in topics:
        w = weights[t.id]
        hist = history.get(t.id, [])
        base = {
            "topic_id": t.id, "name": t.name, "subtopics": t.subtopics,
            "past_paper_frequency": t.past_paper_frequency, "weightage": round(w, 2),
            "history": [{"attempt_number": n, "accuracy": round(r.accuracy * 100, 1)} for r, n in hist],
        }
        if not hist:
            high_weight = max_freq > 0 and t.past_paper_frequency >= max(1, math.ceil(0.5 * max_freq))
            status = "Weak" if high_weight else "Untested"
            assumed = 0.0 if high_weight else 0.5
            reason = (
                f"Not tested yet, and it appears in {t.past_paper_frequency} past-paper question(s) - treat as a gap until proven otherwise."
                if high_weight else "Not tested yet. Take a quiz that includes this topic."
            )
            items.append({**base, "status": status, "accuracy": None, "questions": 0, "reason": reason,
                          "missed_concepts": [], "confidence": "none", "priority": priority(assumed, w),
                          "trend": None, "tested": False})
            continue
        latest, latest_num = hist[-1]
        prev = hist[-2][0] if len(hist) > 1 else None
        items.append({
            **base, "status": latest.status, "accuracy": round(latest.accuracy * 100, 1),
            "questions": latest.total, "reason": latest.reason, "missed_concepts": latest.missed_concepts,
            "confidence": confidence(latest.total), "priority": priority(latest.accuracy, w),
            "trend": round((latest.accuracy - prev.accuracy) * 100, 1) if prev else None,
            "last_attempt_number": latest_num, "tested": True,
        })

    items.sort(key=lambda x: (STATUS_ORDER[x["status"]], -x["priority"]))
    counts = {s: sum(1 for i in items if i["status"] == s) for s in STATUS_ORDER}
    last_attempt = db.scalar(
        select(QuizAttempt).where(QuizAttempt.user_id == user_id).order_by(QuizAttempt.attempt_number.desc()).limit(1)
    )
    return {
        "topics": items,
        "counts": counts,
        "attempts": last_attempt.attempt_number if last_attempt else 0,
        "latest_score": last_attempt.score_pct if last_attempt else None,
        "thresholds": {"weak_below": settings.weak_below * 100, "strong_from": settings.strong_from * 100},
    }
