from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import chat as chat_service
from ..auth import get_current_user
from ..database import get_db
from ..db_models import QuizAttempt, StudyPlan, Topic, User
from ..diagnosis import gap_report
from ..planner import create_plan
from ..schemas import ChatIn, PlanIn

router = APIRouter(prefix="/api", tags=["insights"])


def plan_out(p: StudyPlan | None) -> dict | None:
    if p is None:
        return None
    return {"id": p.id, "version": p.version, "trigger": p.trigger, "created_at": p.created_at.isoformat(),
            "days": p.days, "hours_per_day": p.hours_per_day, "plan": p.plan, "diff": p.diff}


@router.get("/report")
def report(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return gap_report(db, user.id)


@router.get("/plan")
def get_plan(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id).order_by(StudyPlan.version.desc()).limit(1))
    return {"plan": plan_out(p), "settings": {
        "exam_date": user.exam_date.isoformat() if user.exam_date else None, "hours_per_day": user.hours_per_day}}


@router.post("/plan")
def make_plan(body: PlanIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return {"plan": plan_out(create_plan(db, user, body.days, body.hours_per_day, trigger="manual"))}
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/plan/history")
def plan_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plans = db.scalars(select(StudyPlan).where(StudyPlan.user_id == user.id).order_by(StudyPlan.version)).all()
    return [{"version": p.version, "trigger": p.trigger, "created_at": p.created_at.isoformat(),
             "based_on_attempt": p.plan.get("based_on_attempt"), "status_counts": p.plan.get("status_counts")}
            for p in plans]


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    attempts = db.scalars(
        select(QuizAttempt).where(QuizAttempt.user_id == user.id).order_by(QuizAttempt.attempt_number)
    ).all()
    rep = gap_report(db, user.id)
    series = [
        {"topic_id": t["topic_id"], "name": t["name"], "points": t["history"]}
        for t in rep["topics"] if t["history"]
    ]
    # Wide rows for charting: {attempt: 1, overall: 40, "<topic>": 33, ...}
    rows = []
    for a in attempts:
        row = {"attempt": a.attempt_number, "overall": a.score_pct}
        for s in series:
            for pt in s["points"]:
                if pt["attempt_number"] == a.attempt_number:
                    row[s["name"]] = pt["accuracy"]
        rows.append(row)
    scores = [a.score_pct for a in attempts]
    return {
        "attempts": [{"attempt_number": a.attempt_number, "score_pct": a.score_pct, "quiz_id": a.quiz_id,
                      "submitted_at": a.submitted_at.isoformat()} for a in attempts],
        "chart_rows": rows,
        "topic_series": series,
        "summary": {
            "attempts": len(attempts),
            "first_score": scores[0] if scores else None,
            "latest_score": scores[-1] if scores else None,
            "best_score": max(scores) if scores else None,
            "improvement": round(scores[-1] - scores[0], 1) if len(scores) > 1 else None,
            "counts": rep["counts"],
        },
    }


@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    topic = None
    if body.topic_id is not None:
        topic = db.get(Topic, body.topic_id)
        if not topic or topic.user_id != user.id:
            raise HTTPException(404, "Topic not found")
    return chat_service.answer(user.id, body.question, topic, body.history)
