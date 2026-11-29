"""End-to-end: the whole Upload -> Test -> Diagnose -> Plan -> Re-test loop
through the HTTP API, offline."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

SAMPLES = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def auth(client):
    r = client.post("/api/auth/register", json={"email": "tester@example.com", "password": "secret123", "name": "T"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def upload(client, auth, name, doc_type):
    with open(SAMPLES / name, "rb") as f:
        return client.post("/api/documents", headers=auth, data={"doc_type": doc_type}, files={"file": (name, f, "text/plain")})


def test_requires_auth(client):
    assert client.get("/api/topics").status_code == 401


def test_full_loop(client, auth):
    # 1. Upload material -> topic map is built automatically
    assert upload(client, auth, "Biology_Notes.txt", "material").status_code == 200
    r = upload(client, auth, "Biology_Syllabus.txt", "syllabus")
    assert r.status_code == 200
    assert r.json()["topic_map"]["topics"] == 6
    r = upload(client, auth, "Biology_Past_Paper_2024.txt", "past_paper")
    assert r.json()["topic_map"]["past_questions"] == 10

    topics = client.get("/api/topics", headers=auth).json()["topics"]
    assert len(topics) == 6
    photo = next(t for t in topics if t["name"] == "Photosynthesis")
    assert photo["past_paper_frequency"] >= 2 and photo["weightage"] > 1.0

    # 2. Retrieval inspector shows sources with citations
    r = client.post("/api/rag/inspect", headers=auth, json={"query": "Calvin cycle rubisco"}).json()
    assert r["results"][0]["filename"] == "Biology_Notes.txt"
    assert "Calvin" in r["results"][0]["section"]

    # 3. Generate a diagnostic quiz; answers must NOT be sent to the client
    r = client.post("/api/quizzes", headers=auth, json={"per_topic": 2})
    assert r.status_code == 200, r.text
    quiz = r.json()["quiz"]
    assert len(quiz["questions"]) >= 8
    q0 = quiz["questions"][0]
    assert "correct_answer" not in q0 and "explanation" not in q0
    assert q0["citation"]["filename"] == "Biology_Notes.txt" and q0["citation"]["excerpt"]

    # 4. Set study time, then submit: get it all wrong
    assert client.post("/api/plan", headers=auth, json={"days": 5, "hours_per_day": 2}).status_code == 200
    answers = [{"question_id": q["id"], "response": "definitely wrong"} for q in quiz["questions"]]
    r = client.post(f"/api/quizzes/{quiz['id']}/submit", headers=auth, json={"answers": answers}).json()
    assert r["attempt"]["score_pct"] == 0.0
    assert r["plan_updated"] is True
    assert all(a["feedback"] and a["citation"] for a in r["attempt"]["answers"])

    # 5. Gap report: tested topics are Weak, each with a reason
    rep = client.get("/api/report", headers=auth).json()
    tested = [t for t in rep["topics"] if t["tested"]]
    assert tested and all(t["status"] == "Weak" and t["reason"] for t in tested)

    # 6. Re-test with perfect answers -> report and plan update
    quiz2 = client.get(f"/api/quizzes/{quiz['id']}", headers=auth).json()
    # look up correct answers via the stored attempt (as a student would after review)
    att = r["attempt"]
    correct = {a["question_id"]: a["correct_answer"] for a in att["answers"]}
    answers = [{"question_id": q["id"], "response": correct[q["id"]]} for q in quiz2["questions"]]
    r2 = client.post(f"/api/quizzes/{quiz['id']}/submit", headers=auth, json={"answers": answers}).json()
    assert r2["attempt"]["score_pct"] == 100.0

    rep2 = client.get("/api/report", headers=auth).json()
    assert all(t["status"] == "Strong" for t in rep2["topics"] if t["tested"])
    assert any(t["trend"] and t["trend"] > 0 for t in rep2["topics"])

    plan = client.get("/api/plan", headers=auth).json()["plan"]
    assert plan["version"] == 3 and plan["trigger"] == "quiz_submitted"
    assert plan["diff"]["changed"] or plan["diff"]["removed"]

    dash = client.get("/api/dashboard", headers=auth).json()
    assert [a["score_pct"] for a in dash["attempts"]] == [0.0, 100.0]
    assert dash["summary"]["improvement"] == 100.0


def test_chat_is_grounded(client, auth):
    r = client.post("/api/chat", headers=auth, json={"question": "What does rubisco do in the Calvin cycle?"}).json()
    assert r["covered"] and r["sources"]
    assert any("Calvin" in s["section"] for s in r["sources"])

    off_topic = client.post("/api/chat", headers=auth, json={"question": "Who won the football world cup?"}).json()
    assert off_topic["covered"] is False and off_topic["sources"] == []


def test_users_are_isolated(client):
    r = client.post("/api/auth/register", json={"email": "other@example.com", "password": "secret123"})
    other = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/topics", headers=other).json()["topics"] == []
    assert client.get("/api/quizzes/1", headers=other).status_code == 404
