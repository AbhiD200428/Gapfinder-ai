import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..db_models import Quiz, QuizAttempt, Topic, User
from ..diagnosis import submit_attempt
from ..planner import create_plan
from ..quiz import generate_quiz
from ..schemas import QuizCreateIn, SubmitIn

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["quizzes"])


def quiz_out(quiz: Quiz, topic_names: dict[int, str]) -> dict:
    # NOTE: correct answers and explanations are NOT sent before submission.
    return {
        "id": quiz.id, "title": quiz.title, "generated_by": quiz.generated_by, "created_at": quiz.created_at.isoformat(),
        "questions": [
            {
                "id": q.id, "topic_id": q.topic_id, "topic": topic_names.get(q.topic_id, ""), "qtype": q.qtype,
                "question": q.question, "options": q.options, "generated_by": q.generated_by,
                "citation": {"filename": q.source_filename, "page": q.source_page, "section": q.source_section,
                             "excerpt": q.source_excerpt, "retrieval_score": q.retrieval_score},
            }
            for q in quiz.questions
        ],
    }


def attempt_out(a: QuizAttempt, topic_names: dict[int, str]) -> dict:
    return {
        "id": a.id, "quiz_id": a.quiz_id, "attempt_number": a.attempt_number, "score_pct": a.score_pct,
        "submitted_at": a.submitted_at.isoformat(),
        "answers": [
            {
                "question_id": ans.question_id, "question": ans.question.question, "qtype": ans.question.qtype,
                "topic": topic_names.get(ans.question.topic_id, ""), "options": ans.question.options,
                "response": ans.response, "correct_answer": ans.question.correct_answer,
                "is_correct": ans.is_correct, "score": ans.score, "feedback": ans.feedback,
                "citation": f"{ans.question.source_filename}, page {ans.question.source_page}",
            }
            for ans in sorted(a.answers, key=lambda x: x.question.order_index)
        ],
        "topic_results": [
            {"topic_id": r.topic_id, "topic": topic_names.get(r.topic_id, ""), "accuracy": round(r.accuracy * 100, 1),
             "status": r.status, "reason": r.reason, "earned": r.earned, "total": r.total}
            for r in a.topic_results
        ],
    }


def _names(db: Session, user_id: int) -> dict[int, str]:
    return {t.id: t.name for t in db.scalars(select(Topic).where(Topic.user_id == user_id)).all()}


def _own_quiz(db: Session, quiz_id: int, user: User) -> Quiz:
    quiz = db.get(Quiz, quiz_id)
    if not quiz or quiz.user_id != user.id:
        raise HTTPException(404, "Quiz not found")
    return quiz


@router.post("/quizzes")
def create_quiz(body: QuizCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        quiz, warnings = generate_quiz(db, user.id, body.topic_ids, body.per_topic, body.focus)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"quiz": quiz_out(quiz, _names(db, user.id)), "warnings": warnings}


@router.get("/quizzes")
def list_quizzes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quizzes = db.scalars(select(Quiz).where(Quiz.user_id == user.id).order_by(Quiz.created_at.desc())).all()
    attempts = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user.id)).all()
    by_quiz: dict[int, list] = {}
    for a in attempts:
        by_quiz.setdefault(a.quiz_id, []).append({"id": a.id, "attempt_number": a.attempt_number, "score_pct": a.score_pct})
    return [
        {"id": q.id, "title": q.title, "created_at": q.created_at.isoformat(), "generated_by": q.generated_by,
         "num_questions": len(q.questions), "attempts": sorted(by_quiz.get(q.id, []), key=lambda x: x["attempt_number"])}
        for q in quizzes
    ]


@router.get("/quizzes/{quiz_id}")
def get_quiz(quiz_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return quiz_out(_own_quiz(db, quiz_id, user), _names(db, user.id))


@router.post("/quizzes/{quiz_id}/submit")
def submit(quiz_id: int, body: SubmitIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = _own_quiz(db, quiz_id, user)
    valid = {q.id for q in quiz.questions}
    responses = {a.question_id: a.response for a in body.answers if a.question_id in valid}
    attempt = submit_attempt(db, user, quiz, responses)

    plan_updated = False
    if user.exam_date and user.hours_per_day:  # the loop: re-test -> plan updates itself
        try:
            create_plan(db, user, trigger="quiz_submitted")
            plan_updated = True
        except ValueError as exc:
            log.info("Plan not regenerated: %s", exc)
    return {"attempt": attempt_out(attempt, _names(db, user.id)), "plan_updated": plan_updated}


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.get(QuizAttempt, attempt_id)
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Attempt not found")
    return attempt_out(a, _names(db, user.id))
