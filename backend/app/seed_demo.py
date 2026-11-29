"""Create the demo account with sample Biology material and some quiz history.

    python -m app.seed_demo            # create if missing
    python -m app.seed_demo --reset    # wipe the demo user's data and recreate
    python -m app.seed_demo --no-history   # material + topic map only, no quiz attempts

Login: student@demo.com / demo123
"""
from __future__ import annotations

import argparse
import re
import shutil
import textwrap
from pathlib import Path

import pymupdf as fitz
from sqlalchemy import select

from . import vector_store
from .auth import hash_password
from .config import BACKEND_DIR, settings
from .database import SessionLocal, init_db
from .db_models import Document, User
from .diagnosis import submit_attempt
from .ingestion import ingest_file, looks_like_heading
from .planner import create_plan
from .quiz import generate_quiz
from .topic_map import build_topic_map

SAMPLE_DIR = BACKEND_DIR / "sample_data"
SAMPLES = [
    ("Biology_Syllabus.txt", "syllabus"),
    ("Biology_Notes.txt", "material"),
    ("Biology_Past_Paper_2024.txt", "past_paper"),
    ("Biology_Past_Paper_2025.txt", "past_paper"),
]

# Simulated student: fraction of questions answered correctly per topic keyword.
ATTEMPT_PROFILES = [
    {"Cell": 1.0, "Transport": 0.67, "Enzymes": 0.67, "Photosynthesis": 0.0, "Respiration": 0.34, "Genetics": 0.34},
    {"Cell": 1.0, "Transport": 0.67, "Enzymes": 1.0, "Photosynthesis": 0.67, "Respiration": 0.67, "Genetics": 0.34},
]


def text_to_pdf(src: Path, dest: Path) -> None:
    """Render a .txt file as a simple multi-page PDF (form feed = new page),
    so the demo exercises the real PDF path with real page numbers."""
    doc = fitz.open()
    margin, width, height, line_h = 56, 595, 842, 15
    for page_text in src.read_text(encoding="utf-8").split("\f"):
        page = doc.new_page(width=width, height=height)
        y = margin
        for para in [p.strip() for p in page_text.split("\n\n") if p.strip()]:
            lines = para.splitlines()
            for raw in lines:
                heading = looks_like_heading(raw) and len(lines) == 1
                wrapped = [raw] if heading else textwrap.wrap(raw, 92, break_on_hyphens=False) or [""]
                for ln in wrapped:
                    if y > height - margin:
                        page = doc.new_page(width=width, height=height)
                        y = margin
                    page.insert_text((margin, y), ln, fontsize=13 if heading else 10.5,
                                     fontname="hebo" if heading else "helv")
                    y += line_h + (4 if heading else 0)
            y += 10  # paragraph gap -> separate text block in PyMuPDF
    doc.save(dest)
    doc.close()


def ensure_sample_pdfs() -> list[tuple[Path, str]]:
    out_dir = SAMPLE_DIR / "pdf"
    out_dir.mkdir(exist_ok=True)
    files = []
    for name, doc_type in SAMPLES:
        pdf = out_dir / name.replace(".txt", ".pdf")
        text_to_pdf(SAMPLE_DIR / name, pdf)
        files.append((pdf, doc_type))
    return files


def _answer_like(quiz, profile: dict[str, float], topic_names: dict[int, str]) -> dict[int, str]:
    by_topic: dict[int, list] = {}
    for q in quiz.questions:
        by_topic.setdefault(q.topic_id, []).append(q)
    responses = {}
    for tid, qs in by_topic.items():
        key = next((k for k in profile if re.search(rf"\b{k}\b", topic_names[tid], re.I)), None)
        n_right = round(profile.get(key, 0.5) * len(qs))
        for i, q in enumerate(qs):
            if i < n_right:
                responses[q.id] = q.correct_answer
            else:
                wrong = [o for o in q.options if o != q.correct_answer]
                responses[q.id] = wrong[0] if wrong else "I don't know"
    return responses


def seed(reset: bool = False, history: bool = True) -> None:
    init_db()
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == settings.demo_email))
        if user and not reset:
            print(f"Demo user already exists ({settings.demo_email}). Use --reset to recreate.")
            return
        if user:
            for d in db.scalars(select(Document).where(Document.user_id == user.id)).all():
                vector_store.delete_document(user.id, d.id)
            shutil.rmtree(settings.uploads_dir / str(user.id), ignore_errors=True)
            db.delete(user)
            db.commit()

        user = User(email=settings.demo_email, name="Demo Student", password_hash=hash_password(settings.demo_password))
        db.add(user)
        db.commit()
        print(f"Created {settings.demo_email} / {settings.demo_password}")

        dest_dir = settings.uploads_dir / str(user.id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        for pdf, doc_type in ensure_sample_pdfs():
            dest = dest_dir / pdf.name
            shutil.copy(pdf, dest)
            doc = Document(user_id=user.id, filename=pdf.name, doc_type=doc_type, stored_path=str(dest))
            db.add(doc)
            db.flush()
            chunks, pages = ingest_file(dest, pdf.name, doc_type, doc.id)
            vector_store.add_chunks(user.id, chunks)
            doc.num_pages, doc.num_chunks = pages, len(chunks)
            db.commit()
            print(f"  ingested {pdf.name}: {pages} pages, {len(chunks)} chunks")

        result = build_topic_map(db, user.id)
        print(f"  topic map: {result}")
        if not history:
            return

        from .db_models import Topic
        names = {t.id: t.name for t in db.scalars(select(Topic).where(Topic.user_id == user.id)).all()}
        for i, profile in enumerate(ATTEMPT_PROFILES):
            quiz, warnings = generate_quiz(db, user.id, None, per_topic=3, focus="all")
            attempt = submit_attempt(db, user, quiz, _answer_like(quiz, profile, names))
            print(f"  attempt {attempt.attempt_number}: {attempt.score_pct}% ({len(quiz.questions)} questions) {warnings or ''}")
            if i == 0:
                create_plan(db, user, days=7, hours_per_day=2, trigger="manual")
            else:
                create_plan(db, user, trigger="quiz_submitted")
        print("  revision plan created (7 days x 2 h)")
    finally:
        db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--no-history", action="store_true")
    args = ap.parse_args()
    seed(reset=args.reset, history=not args.no_history)
