from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..db_models import Document, PastQuestion, Topic, User
from ..providers.embeddings import get_embedder
from ..rag_engine import retrieve
from ..schemas import InspectIn
from ..topic_map import build_topic_map, topic_weightage

router = APIRouter(prefix="/api", tags=["topics"])


@router.get("/topics")
def list_topics(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    topics = db.scalars(
        select(Topic).where(Topic.user_id == user.id, Topic.active.is_(True)).order_by(Topic.order_index)
    ).all()
    weights = topic_weightage(topics)
    rows = db.execute(
        select(PastQuestion, Document.filename)
        .join(Document, Document.id == PastQuestion.document_id)
        .where(PastQuestion.user_id == user.id)
    ).all()
    by_topic: dict[int | None, list] = {}
    for pq, fname in rows:
        by_topic.setdefault(pq.topic_id, []).append(
            {"id": pq.id, "text": pq.text, "source": f"{fname}, page {pq.page}", "match_score": pq.match_score}
        )
    return {
        "topics": [
            {
                "id": t.id, "name": t.name, "subtopics": t.subtopics,
                "past_paper_frequency": t.past_paper_frequency, "weightage": round(weights[t.id], 2),
                "past_questions": by_topic.get(t.id, []),
            }
            for t in topics
        ],
        "unmapped_questions": by_topic.get(None, []),
    }


@router.post("/topics/build")
def rebuild(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return build_topic_map(db, user.id)


@router.post("/rag/inspect")
def inspect(body: InspectIn, user: User = Depends(get_current_user)):
    """Retrieval only - shows exactly what the LLM would be given for a query."""
    bad = set(body.doc_types) - {"syllabus", "material", "past_paper"}
    if bad:
        raise HTTPException(400, f"Unknown doc types: {bad}")
    chunks = retrieve(user.id, body.query, k=body.k, doc_types=tuple(body.doc_types), apply_threshold=False)
    threshold = get_embedder().min_relevance
    return {
        "embedder": get_embedder().name,
        "threshold": threshold,
        "results": [{**c.to_dict(), "passes_threshold": c.score >= threshold} for c in chunks],
    }
