"""Unit tests for the deterministic parts: chunking, parsing, scoring, planning."""
from datetime import date
from pathlib import Path

from app.diagnosis import classify, confidence, priority
from app.ingestion import Page, chunk_pages, extract_lines, looks_like_heading
from app.planner import RETEST_MIN, allocate, schedule
from app.topic_map import extract_questions_heuristic, parse_syllabus_heuristic

SAMPLES = Path(__file__).resolve().parent.parent / "sample_data"


# ----------------------------- ingestion -----------------------------------

def test_heading_detection():
    assert looks_like_heading("4.2 Light-Dependent Reactions")
    assert looks_like_heading("Chapter 3: Enzymes")
    assert looks_like_heading("PHOTOSYNTHESIS")
    assert not looks_like_heading("The Calvin cycle takes place in the stroma.")
    assert not looks_like_heading("Explain how enzymes work?")


def test_chunks_respect_sections_and_sentences():
    long_para = " ".join(f"Sentence number {i} talks about chloroplasts." for i in range(40))
    pages = [Page(1, ["1.1 First Section", long_para]), Page(2, ["1.2 Second Section", "Mitochondria are the site of aerobic respiration and make ATP."])]
    chunks = chunk_pages(pages, "notes.pdf", "material", document_id=7, size=300, overlap=60)

    assert len(chunks) > 2
    assert all(c.text.endswith(".") for c in chunks), "chunks must end on a sentence boundary"
    assert all(len(c.text) <= 360 for c in chunks)
    first, last = chunks[0], chunks[-1]
    assert first.section == "1.1 First Section" and first.page == 1
    assert last.section == "1.2 Second Section" and last.page == 2
    assert "mitochondria" in last.text.lower() and "chloroplasts" not in last.text, "no overlap across sections"
    # overlap: the start of chunk 2 repeats the end of chunk 1
    assert chunks[1].text.split(". ")[0] in chunks[0].text
    assert first.metadata["document_id"] == 7 and first.metadata["filename"] == "notes.pdf"


# ----------------------------- topic map -----------------------------------

def test_parse_sample_syllabus():
    lines = [ln for _, ln in extract_lines(SAMPLES / "Biology_Syllabus.txt")]
    topics = parse_syllabus_heuristic(lines)
    assert [t["name"] for t in topics] == [
        "Cell Structure and Function", "Transport Across Membranes", "Enzymes",
        "Photosynthesis", "Cellular Respiration", "Genetics and Inheritance",
    ]
    assert len(topics[3]["subtopics"]) == 4
    assert topics[3]["subtopics"][2].startswith("The Calvin cycle")


def test_extract_past_questions():
    qs = extract_questions_heuristic(extract_lines(SAMPLES / "Biology_Past_Paper_2024.txt"))
    assert len(qs) == 10
    assert all("marks" not in q.lower() for _, q in qs), "mark allocations are stripped"
    assert qs[0][1].startswith("Explain the role of photolysis")


# ----------------------------- diagnosis -----------------------------------

def test_classification_thresholds():
    assert classify(0.0) == "Weak"
    assert classify(0.49) == "Weak"
    assert classify(0.50) == "Medium"
    assert classify(0.79) == "Medium"
    assert classify(0.80) == "Strong"
    assert classify(1.0) == "Strong"


def test_priority_and_confidence():
    assert priority(0.25, 2.0) == 1.5        # weak + frequently examined
    assert priority(0.25, 1.0) == 0.75       # weak but rarely examined
    assert priority(1.0, 2.0) == 0.0         # mastered
    assert confidence(2) == "low" and confidence(4) == "medium" and confidence(8) == "high"


# ----------------------------- planner -------------------------------------

def _topics():
    return [
        {"topic_id": 1, "name": "Photosynthesis", "status": "Weak", "priority": 1.6, "accuracy": 20.0},
        {"topic_id": 2, "name": "Genetics", "status": "Weak", "priority": 1.2, "accuracy": 40.0},
        {"topic_id": 3, "name": "Enzymes", "status": "Medium", "priority": 0.5, "accuracy": 60.0},
        {"topic_id": 4, "name": "Cells", "status": "Strong", "priority": 0.0, "accuracy": 100.0},
    ]


def test_allocation_prioritises_weak_topics():
    alloc, dropped = allocate(_topics(), 600)
    assert not dropped
    assert sum(alloc.values()) <= 600
    assert alloc[1] > alloc[2] > alloc[3] > alloc[4]
    assert alloc[4] == 15, "strong topics only get a short review"


def test_allocation_drops_lowest_priority_when_time_is_short():
    alloc, dropped = allocate(_topics(), 60)
    assert dropped == ["Enzymes"]
    assert set(alloc) <= {1, 2, 4}


def test_schedule_respects_daily_capacity_and_spacing():
    plan = schedule(_topics(), days=5, hours_per_day=2, start=date(2026, 1, 1))
    days = plan["schedule"]
    assert len(days) == 5
    assert all(d["total_minutes"] <= 120 for d in days)
    assert days[-1]["sessions"][-1]["phase"] == "retest"
    assert days[-1]["sessions"][-1]["minutes"] == RETEST_MIN
    # each topic's review happens after its first learn session
    for tid in (1, 2):
        learn_day = min(d["day"] for d in days for s in d["sessions"] if s["topic_id"] == tid and s["phase"] == "learn")
        review_days = [d["day"] for d in days for s in d["sessions"] if s["topic_id"] == tid and s["phase"] == "review"]
        assert review_days and min(review_days) > learn_day
    # interleaving: no topic gets more than 90 minutes on one day
    for d in days:
        per_topic = {}
        for s in d["sessions"]:
            if s["topic_id"]:
                per_topic[s["topic_id"]] = per_topic.get(s["topic_id"], 0) + s["minutes"]
        assert max(per_topic.values(), default=0) <= 90
