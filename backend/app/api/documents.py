import logging
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import vector_store
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..db_models import Document, Topic, User
from ..ingestion import DOC_TYPES, ingest_file
from ..topic_map import build_topic_map, map_past_questions

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])
ALLOWED = {".pdf", ".txt", ".md"}


def doc_out(d: Document) -> dict:
    return {
        "id": d.id, "filename": d.filename, "doc_type": d.doc_type, "num_pages": d.num_pages,
        "num_chunks": d.num_chunks, "created_at": d.created_at.isoformat(),
    }


def _refresh_topics(db: Session, user_id: int, doc_type: str) -> dict | None:
    if doc_type == "syllabus":
        return build_topic_map(db, user_id)
    if doc_type == "past_paper" and db.scalar(select(Topic.id).where(Topic.user_id == user_id).limit(1)):
        return map_past_questions(db, user_id)
    return None


@router.get("")
def list_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.created_at)).all()
    return [doc_out(d) for d in docs]


@router.post("")
def upload(
    file: UploadFile = File(...),
    doc_type: str = Form(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if doc_type not in DOC_TYPES:
        raise HTTPException(400, f"doc_type must be one of {', '.join(DOC_TYPES)}")
    original = Path(file.filename or "upload.txt").name
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, "Only PDF, .txt or .md files are supported")
    data = file.file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File too large (max {settings.max_upload_mb} MB)")

    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", original)  # never trust client filenames on disk
    dest_dir = settings.uploads_dir / str(user.id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex[:8]}_{safe}"
    dest.write_bytes(data)

    doc = Document(user_id=user.id, filename=original, doc_type=doc_type, stored_path=str(dest))
    db.add(doc)
    db.flush()
    try:
        chunks, pages = ingest_file(dest, original, doc_type, doc.id)
    except Exception as exc:
        db.rollback()
        dest.unlink(missing_ok=True)
        log.exception("Ingestion failed")
        raise HTTPException(400, f"Couldn't read this file: {exc}")
    if not chunks:
        db.rollback()
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "No text found. If this is a scanned PDF, run OCR on it first.")
    try:
        vector_store.add_chunks(user.id, chunks)
    except Exception as exc:
        db.rollback()
        dest.unlink(missing_ok=True)
        log.exception("Embedding failed")
        raise HTTPException(502, f"Embedding service failed: {exc}")

    doc.num_pages, doc.num_chunks = pages, len(chunks)
    db.commit()
    return {"document": doc_out(doc), "topic_map": _refresh_topics(db, user.id, doc_type)}


@router.delete("/{doc_id}")
def delete_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if not doc or doc.user_id != user.id:
        raise HTTPException(404, "Document not found")
    vector_store.delete_document(user.id, doc.id)
    Path(doc.stored_path).unlink(missing_ok=True)
    doc_type = doc.doc_type
    db.delete(doc)
    db.commit()
    return {"deleted": doc_id, "topic_map": _refresh_topics(db, user.id, doc_type)}
