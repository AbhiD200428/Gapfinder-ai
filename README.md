# GapFinder AI

**Find what the student doesn't know.** Upload a syllabus, notes and past papers; GapFinder tests the student with
questions grounded in their own material, diagnoses weak topics, and builds a revision plan that updates every time
they re-test.

```
Upload → Topic map → Diagnostic quiz → Gap report → Revision plan → Re-test → plan updates
```

---

## Quick start

Requirements: Python 3.10+, Node 20.19+ (Vite 8 won't start on older Node; `nvm install 22 && nvm use 22`).

```bash
# 1. Backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cp .env.example .env                 # optional: add GEMINI_API_KEY

cd backend
python -m app.seed_demo              # demo user + sample Biology material + 2 quiz attempts
uvicorn app.main:app --reload        # http://localhost:8000/docs

# 2. Frontend (new terminal)
cd frontend
npm install
npm run dev                          # http://localhost:5173
```

**Demo login:** `student@demo.com` / `demo123` (or click "Use demo account" on the login screen).

**Single-process mode:** run `npm run build` in `frontend/`, then FastAPI serves the built app at
http://localhost:8000.

### With or without an API key

| Mode | When | Questions | Embeddings | Chat |
|---|---|---|---|---|
| **Gemini** | `GEMINI_API_KEY` set | MCQ + short answer written by Gemini from retrieved passages | `gemini-embedding-001` (semantic) | Grounded explanation with `[S#]` citations |
| **Offline** | no key | Fill-in-the-blank from sentences in the notes | Local hashing embedder (lexical) | Quotes the most relevant sentences with citations |

Offline mode exists so the demo **never breaks** because of a missing key, rate limit or bad Wi-Fi at the judging
table. If Gemini fails on one topic, that topic falls back to offline questions and the UI says so.

---

## Where retrieval is used, where generation is used, and how they're kept apart

This is the core requirement, so it's enforced in code, not only in prompts.

```
                ┌──────────────────────── STAGE A: RETRIEVAL ────────────────────────┐
 topic/question │ embed query → ChromaDB search (this user's collection,             │
 ─────────────► │ filtered by doc_type) → top-k chunks + metadata                     │
                │ → drop chunks below the relevance threshold                         │
                └──────────────────────────────┬──────────────────────────────────────┘
                                               │ list[RetrievedChunk]  (text + file/page/section)
                                               │ nothing retrieved? → refuse, no LLM call
                ┌──────────────────────────────▼─────── STAGE B: GENERATION ──────────┐
                │ prompt = task + grounding rules + chunks numbered [S1]..[Sn]        │
                │ LLM returns JSON (schema-enforced) that refers to sources by number │
                │ → validate: number in range? options well-formed? else drop         │
                │ → citation built from Stage-A metadata, never from model text       │
                └─────────────────────────────────────────────────────────────────────┘
```

| Feature | Retrieval (Stage A) | Generation (Stage B) | Neither (plain code) |
|---|---|---|---|
| Topic map | all syllabus text | topic extraction (Gemini, regex fallback) | upsert topics |
| Exam weightage | embeddings of questions vs topic profiles | – | count matches, normalise |
| Diagnostic quiz | top-k passages per topic | questions + explanations | validation |
| Grading | the question's stored source passage | short-answer feedback | MCQ grading (string match) |
| Gap report | – | one-sentence reason per topic, from quiz data | accuracy, thresholds, priority |
| Revision plan | "Read: file, page" pointers per topic | short focus note per topic | time allocation + scheduling |
| Explain-this-topic chat | top-k passages for the question | grounded answer with `[S#]` | refusal when nothing relevant |

Why this holds:

1. **Generation functions never receive a query, only chunks.** `rag_engine.generate_grounded_json(task, chunks, schema)`
   can't search, so the model can only see what Stage A selected.
2. **The model can't invent a citation.** It returns `source_index: 2`; `resolve_source()` maps that to
   `Biology_Notes.pdf, page 4, §4.3 The Calvin Cycle`. An out-of-range index means the question is dropped.
   (`tests/test_llm_guardrails.py` checks exactly this.)
3. **Below-threshold passages are filtered out before the LLM.** Weakly related text is where confident hallucinations come from.
   No relevant passages means "your material doesn't cover this", without calling the model at all.
4. **Numbers are never generated.** Accuracy, Weak/Medium/Strong thresholds, priority and the schedule are Python.
   The LLM only writes language: questions, explanations, reasons, focus notes.

You can watch Stage A directly in the app: **Topic map → "See what the AI reads"** shows the retrieved passages,
their similarity scores, and which ones cleared the threshold.

---

## How the diagnosis works

- **Accuracy per topic** comes from the most recent attempt that tested it (short answers can score 0.5).
- **Status:** Weak < 50% ≤ Medium < 80% ≤ Strong. An *untested* topic that's common in past papers is Weak by default.
- **Weightage** = 1 + (past-paper frequency ÷ highest frequency), so it ranges from 1.0 to 2.0.
- **Priority** = (1 − accuracy) × weightage. The gap report and the plan are both ordered by it.
- **Confidence** is shown as low when a topic was judged on fewer than 3 questions. Two wrong answers might just be bad luck.

**Revision plan:** minutes are split in proportion to priority (30-minute minimum per topic; strong topics only get
a 15-minute review if there's spare time). Blocks of an hour or more become *Learn* plus a *Review* on a later day.
No topic gets more than 90 minutes in one day, which forces interleaving. Re-test slots are reserved mid-way and on the
last day. After every quiz submission the plan is rebuilt and a diff ("Photosynthesis 5 h 15 min to 3 h") is shown.

---

## Project structure

```
gapfinder-ai/
├── backend/
│   ├── app/
│   │   ├── main.py            FastAPI app, CORS, serves frontend/dist
│   │   ├── config.py          every setting, overridable from .env
│   │   ├── database.py        SQLite engine + sessions
│   │   ├── db_models.py       tables: users, documents, topics, quizzes, attempts, topic_results, plans
│   │   ├── schemas.py         API bodies + LLM JSON output schemas
│   │   ├── auth.py            PBKDF2 passwords, JWT bearer tokens
│   │   ├── ingestion.py       PDF/text extraction, heading detection, sentence-aware chunking
│   │   ├── vector_store.py    ChromaDB wrapper (one collection per user per embedding model)
│   │   ├── rag_engine.py      ★ Stage A retrieve() / Stage B generate_grounded_json()
│   │   ├── topic_map.py       syllabus parsing, past-question extraction, weightage
│   │   ├── quiz.py            question generation (LLM + offline) and grading
│   │   ├── diagnosis.py       attempt submission, topic results, gap report
│   │   ├── planner.py         time allocation, scheduling, plan diffs
│   │   ├── chat.py            explain-this-topic assistant
│   │   ├── seed_demo.py       demo account + sample PDFs + simulated attempts
│   │   ├── providers/         llm.py (Gemini / none), embeddings.py (Gemini / hashing)
│   │   └── api/               route modules
│   ├── sample_data/           Biology syllabus, notes, two past papers (.txt; PDFs generated)
│   └── tests/                 16 tests: logic, LLM guardrails, full API flow
├── frontend/src/
│   ├── pages/                 Login, Materials, TopicMap, Quiz, GapReport, RevisionPlan, Progress
│   ├── components/            Layout, TopicChat drawer, UI primitives
│   └── lib/                   api client, auth context, useApi hook
├── .env.example
└── BEGINNER_GUIDE.md
```

## API overview

Interactive docs at `/docs`. All routes except login/register/status need `Authorization: Bearer <token>`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/login`, `/api/auth/register` | get a token |
| GET/POST/DELETE | `/api/documents` | list / upload (multipart: `file`, `doc_type`) / delete |
| GET | `/api/topics` | topic map with past-paper questions and weightage |
| POST | `/api/topics/build` | rebuild topic map |
| POST | `/api/rag/inspect` | retrieval only: what the LLM would be given |
| POST | `/api/quizzes` | generate quiz (`focus`: all \| weak, `per_topic`) |
| GET | `/api/quizzes/{id}` | questions (correct answers are **not** included) |
| POST | `/api/quizzes/{id}/submit` | grade, diagnose, rebuild plan |
| GET | `/api/report` | gap report |
| GET/POST | `/api/plan` | latest plan / build with `days`, `hours_per_day` |
| GET | `/api/dashboard` | attempts and per-topic history |
| POST | `/api/chat` | grounded explanation |

## Tests

```bash
cd backend && pytest -q
```

- `test_logic.py`: chunking, syllabus parsing, past-question extraction, thresholds, priority, planner constraints.
- `test_llm_guardrails.py`: a fake LLM returns bad citations and malformed questions; they must be rejected.
- `test_api_flow.py`: the full loop over HTTP: upload → quiz → all wrong → Weak → all right → Strong → plan diff,
  plus chat refusal and per-user isolation.

## Known limitations

- Offline embeddings match on shared words, not meaning, so one sample past-paper question (glycolysis) is matched
  to the wrong topic offline. Gemini embeddings fix this.
- Scanned PDFs need OCR first; the upload says so instead of failing silently.
- 2–3 questions per topic is a fast diagnosis, not a precise one. The UI flags low-confidence results.
- SQLite + local Chroma suit a single machine. For multi-user hosting, use Postgres + pgvector or a hosted vector DB.
