# How to build a project like GapFinder: a beginner's guide

This guide explains **how** the project was approached, not just what the code does. Use it two ways:

- **As practice:** read sections 1–4, close this repo, and try building it yourself. Come back and compare.
- **As a study guide:** read section 5 to see where the reference ideas were changed and why, and section 6 for the
  real bugs hit while building.

---

## 1. Before writing any code: understand the problem

Most beginners open an editor first. Professionals spend the first hour on paper.

### 1.1 Reduce the problem statement to one sentence

The brief is long, but one line in it decides everything:

> "Chat can support the experience, but **the main output must be a diagnosis**, not just answers."

So this is **not a chatbot project**. A team that builds a beautiful RAG chatbot and a thin quiz has missed the point.
The heart of the product is:

```
Upload → Test → Find weak spots → Plan → Re-test → Plan updates
```

If you can only build one thing well, build that loop end to end, even if every step is crude.

### 1.2 Turn the brief into a requirements checklist

Copy every "must" into a table, and keep the table open while you build. Judges score against this list.

| Requirement | Type | Where it lives here |
|---|---|---|
| Upload syllabus, notes, past papers (PDF/text) | Feature | `ingestion.py`, `api/documents.py`, `Materials.jsx` |
| Topic map from syllabus | Feature | `topic_map.py`, `TopicMap.jsx` |
| Map past-paper questions to topics (retrieval) | Feature | `topic_map.map_past_questions` |
| Quiz grounded in material, with citations | **Mandatory AI** | `quiz.py` + `rag_engine.py` |
| Explain why answers are right or wrong | **Mandatory AI** | `quiz.grade` |
| Weak / Medium / Strong with reasons | **Mandatory AI** | `diagnosis.py`, `GapReport.jsx` |
| Plan ordered by priority and time, adapts | **Mandatory AI** | `planner.py`, `RevisionPlan.jsx` |
| Chat that answers only from uploads | Feature | `chat.py`, `TopicChat.jsx` |
| Progress across attempts | Feature | `api/insights.dashboard`, `Progress.jsx` |
| Login with demo credentials, saved data | Feature | `auth.py`, `seed_demo.py` |
| Explain where retrieval vs generation is used | **Mandatory AI** | README section + `rag_engine.py` docstring |

Notice the last row. It isn't code, it's an explanation. People lose easy marks by forgetting deliverables like this.

### 1.3 Decide what "done" looks like for the demo

Write the 3-minute demo script **before** building (see section 8). Anything not in the script is lower priority.

---

## 2. The concepts you need (and nothing more)

You don't need to master ML. You need to understand these six ideas well enough to explain them to a judge.

| Concept | Plain explanation | You understand it when you can… |
|---|---|---|
| **Chunking** | Split long documents into ~500–800 character passages, each tagged with file, page and section. | explain why one 300-page vector is useless and why chunks overlap. |
| **Embeddings** | A function that turns text into a list of numbers so that similar meanings give nearby vectors. | say why "photolysis" and "splitting water with light" can match even with no shared words (semantic embeddings), and why the offline hashing embedder *can't* do that. |
| **Vector search** | Find the chunks whose vectors are closest (cosine similarity) to the query's vector. | explain what a similarity score of 0.12 vs 0.6 means and why you need a threshold. |
| **RAG** | Retrieve relevant chunks first, then make the LLM answer *using only those chunks*. | draw the two stages on a whiteboard. |
| **Structured output** | Force the LLM to return JSON matching a schema (Pydantic model) instead of free text. | explain why parsing free-text LLM output with regex is fragile. |
| **JWT auth** | After login the server gives a signed token; the browser sends it with every request. | explain why the server can trust the token without a database lookup for the signature. |

**Learning tip:** for each one, write a 20-line script that does only that thing before touching the real project.
For example: embed 5 sentences, compute cosine similarity between all pairs, print the matrix. Ten minutes like that
teach more than an hour of tutorials.

---

## 3. Build order: vertical slices, not layers

The classic beginner mistake is building in layers: all the database models, then all the APIs, then all the UI.
After 20 hours nothing works end to end, and the integration bugs show up at the last minute.

Instead, build **thin vertical slices**. Each milestone below ends with something you can click or curl.

| # | Milestone | Proof it works | Rough time (hackathon) |
|---|---|---|---|
| 0 | FastAPI hello world + SQLite + seeded demo user + login endpoint | `curl` login returns a token | 1–2 h |
| 1 | Upload a `.txt`, chunk it, store in Chroma, search it | a `/rag/inspect` call returns the right paragraph | 2–3 h |
| 2 | Generate 2 questions for **one hard-coded topic** from retrieved chunks | JSON questions with a correct citation | 2 h |
| 3 | Submit answers → per-topic accuracy → Weak/Medium/Strong | a gap report JSON for one topic | 2 h |
| 4 | Parse the syllabus into topics; loop milestones 2–3 over all topics | full quiz + full report | 3 h |
| 5 | Planner: priority + time budget → day-by-day schedule; rebuild after submit | plan changes after a better attempt | 2–3 h |
| 6 | Minimal React UI for the loop (login, upload, quiz, report, plan) | click through the whole loop | 4–6 h |
| 7 | Past-paper weightage, chat, progress chart | the "extra" features | 3–4 h |
| 8 | PDF support, error states, offline fallback, polish, tests | survives a hostile demo | rest |

Key points:

- **Milestone 2 hard-codes a topic.** Don't build syllabus parsing until you've proven question generation works.
  Hard-coding is a legitimate tool for de-risking the hardest part first.
- **The UI comes after the loop works in the API.** FastAPI's `/docs` page is your UI until milestone 6.
- **PDF support is milestone 8.** Text files exercise the same pipeline. PDFs add extraction quirks you don't
  want to debug while the core is unproven.

### If you're short on time, cut in this order

1. Progress chart (show the attempts as a table instead)
2. Chat assistant (it's explicitly "support", not the core)
3. Past-paper weightage (use weightage = 1 for every topic)
4. Short-answer questions (MCQ only)
5. Plan diffs and spaced review sessions

Never cut: grounded questions with citations, the gap report with reasons, or the plan updating after a re-test.
That's the product.

---

## 4. How to structure the code

A rule that keeps this codebase readable: **each file has one job, and you can name it in five words.**

| File | Its one job |
|---|---|
| `ingestion.py` | turn files into tagged chunks |
| `vector_store.py` | store and search chunk vectors |
| `rag_engine.py` | retrieve, then generate from what was retrieved |
| `quiz.py` | write questions and grade answers |
| `diagnosis.py` | turn answers into a diagnosis |
| `planner.py` | turn a diagnosis into a schedule |
| `api/*.py` | HTTP in, HTTP out, nothing clever |

Route handlers are thin: they validate input, call a service function, and shape the response. All the logic sits in
the service modules, which is why the tests can call `schedule()` or `classify()` directly without HTTP.

**Reading order for this repo:** `config.py` → `ingestion.py` → `rag_engine.py` → `quiz.py` → `diagnosis.py` →
`planner.py` → `api/quizzes.py` → `frontend/src/pages/GapReport.jsx`.

---

## 5. What changed from the reference ideas, and why

The assignment came with example code. It's a good starting point, but it has problems a professional would catch.
Comparing the two is the most useful learning exercise in this guide.

### 5.1 Bugs in the reference snippets

| Reference | Problem | What this repo does |
|---|---|---|
| Upload categories are *Syllabus / Study Material / Past Papers*, but retrieval filters `where={"doc_type": "notes"}` | The labels don't match, so **retrieval returns nothing** and every quiz is empty. A silent bug: no error, just no results. | One constant, `DOC_TYPES = ("syllabus", "material", "past_paper")`, used everywhere. |
| One shared collection `"student_materials"`, no user filter in the query | **Student A's quiz can use Student B's notes.** A privacy bug and a correctness bug. | One collection per user (`user_{id}_{model}`); `test_users_are_isolated` checks it. |
| Chunking `text[i : i+600]` with step 500 | Cuts mid-word and mid-sentence, so the LLM sees fragments like "…photosynth". No `section_heading`, although Step 2 asks for one. | Sentence-aware chunks that restart at every heading and carry the section name for citations. |
| The LLM is told to "include the exact citation" | Models paraphrase or invent file names and pages. A wrong citation is worse than none, because it looks trustworthy. | The model returns `source_index`; the citation is built from metadata. Invalid index → question dropped. |
| `accuracy = 0` when `total == 0` | Untested topics show up as "Weak" with no explanation, which misleads the student. | A separate **Untested** status; only untested topics that are common in exams count as Weak, with a reason that says so. |
| Priority `(1 - acc) * (1 + freq * 0.2)` | Grows without limit as papers are added, so 20 past papers swamp everything. | Normalised weightage, 1.0 to 2.0 (relative to the most frequent topic). |

### 5.2 Design decisions worth copying

1. **Code for maths, LLM for language.** Thresholds, priority and scheduling are deterministic Python: testable,
   reproducible and explainable. An LLM asked to "make a 7-day schedule" will sometimes forget a topic or exceed
   the hours. Here, the LLM only writes the sentences.
2. **Grade MCQs without an LLM.** Comparing two strings doesn't need AI. Using AI where it adds nothing makes the
   app slower, costlier and less reliable.
3. **Don't send answers to the browser before submission.** The reference doesn't mention it. Anyone opening
   DevTools could read them otherwise.
4. **Refuse before calling the LLM.** If retrieval finds nothing relevant, the chat says the material doesn't cover
   it, with no model call. That's cheaper and can't hallucinate.
5. **Offline mode.** Every LLM call has a fallback. Rate limits during a demo are common, and an app that degrades
   gracefully beats one that shows a stack trace.
6. **Snapshot each diagnosis.** `TopicResult` stores the result of each attempt. History stays honest, the
   progress chart is a simple query, and the LLM writes each reason once, not on every page load.
7. **Topics are updated, never deleted when history exists.** Re-uploading a syllabus keeps old attempts attached
   to the right topics.
8. **Show uncertainty.** Two questions per topic can't really tell weak from unlucky, so the UI says "re-test before
   trusting it". Being honest about limits impresses judges more than false precision.
9. **Make the RAG visible.** The "See what the AI reads" panel turns the hardest-to-explain requirement into a live demo.

---

## 6. Real bugs hit while building this

Professionals write bugs too. The difference is catching them quickly. Every one of these happened during this build.

| Bug | How it showed up | Lesson |
|---|---|---|
| The seed script matched topic keyword `"Cell"` to "**Cell**ular Respiration" | The simulated score came out 61% instead of the planned 50% | Substring matching is a trap. Use word boundaries (`\bcell\b`) or exact IDs. |
| Chunk overlap made a one-off phrase look like recurring terminology | Offline distractors like "wall resists" | Overlap duplicates text. Count statistics over **unique sentences**, not chunks. |
| `useEffect(() => el.scrollIntoView())` crashed the page | Blank screen on opening chat: "destroy_ is not a function" | An arrow without braces *returns* the value. Newer browsers return a Promise from `scrollIntoView`, and React tried to call it as cleanup. Always use braces in effects. |
| A word repeated many times dominated the lexical embedding | Questions that merely mentioned "cell" (e.g. glycolysis "in the cell") drifted to the Cell topic | Use sublinear term frequency (1 + log tf), and enrich short topic names with retrieved passages (query expansion). Mapping went from 16/20 to 19/20 correct. |
| Chroma rejected the collection name `"t"` | Exception in the first experiment | Libraries have rules. Test them in a 10-line script before building on them. |
| A test failed because the test text was 38 characters, under the 40-character minimum chunk | The code was right, the test data was wrong | When a test fails, check the test as carefully as the code. |
| (Avoided) Python's `hash()` for the offline embedder | Would give different vectors after every restart, silently breaking search | `hash()` is randomised per process for strings. Use `hashlib` for anything persisted. |

How these were caught: by **looking at the actual output**. Printing the generated questions, opening screenshots
of every page, reading the past-paper mapping line by line. "The tests pass" isn't the same as "it works".

---

## 7. Testing strategy (small but effective)

You don't need 200 tests. You need the right three kinds:

1. **Unit tests for deterministic logic.** Thresholds at the boundaries (0.49, 0.50, 0.79, 0.80), planner
   constraints (never exceed daily hours, review after learn), chunking rules. Fast and exact.
2. **Guardrail tests with a fake LLM.** You can't unit-test Gemini, but you can test *your code's reaction* to bad
   output: a fake model returns an invalid citation and a 3-option MCQ, and the test checks both are rejected.
3. **One end-to-end flow test.** Register → upload → quiz → submit all wrong → Weak → submit all right → Strong →
   plan changed. If this passes, the demo works.

Run the suite before every commit. It takes about 2 seconds.

---

## 8. Presenting to judges (3-minute script)

1. **The problem (20 s):** "Students can't ask about gaps they don't know they have. So we test first, then diagnose."
2. **Topic map (20 s):** the syllabus becomes topics; past papers show Photosynthesis is asked 7 times.
3. **Quiz (40 s):** every question shows its source page; submit; the explanations cite the notes.
4. **Gap report (40 s):** "This is the main output." Weak/Medium/Strong, sorted by priority, each with a reason.
5. **Plan (30 s):** 7 days × 2 hours, weakest and most-examined first; show the "what changed" box from the re-test.
6. **Proof of grounding (30 s):** open "See what the AI reads", search a term, show the passages and the threshold.
   Ask the chat something off-syllabus and show it refuse.

Have the demo account pre-seeded, and keep offline mode as a backup if the Wi-Fi dies.

---

## 9. Common beginner mistakes on AI projects

- **Trusting the LLM's output shape.** Validate everything: option count, answer in options, index in range.
- **Putting secrets in code.** API keys go in `.env`, which goes in `.gitignore`.
- **One giant prompt that does everything.** Small, single-purpose prompts are easier to debug and to validate.
- **No fallback.** Every external call can fail: catch the error, degrade gracefully, and tell the user.
- **Skipping the "boring" parts.** Empty states, error messages and a working demo login are what judges touch first.
- **Not reading your own output.** Generate ten questions and actually read them. You'll find problems no test catches.

---

## 10. Practice exercises (in order of difficulty)

1. Add a **"Did you mean…?"** hint: when chat refuses, suggest the closest topic name.
2. Add **OpenAI as a second provider** behind the same interface in `providers/llm.py`.
3. Add **hybrid search**: combine vector similarity with keyword (BM25) scores. It often fixes exact-term misses.
4. Build a **retrieval eval set**: 20 (question, correct section) pairs, plus a script that reports hit rate@4.
   Use it to tune `CHUNK_SIZE` and the threshold with data instead of guesses.
5. Add **teacher view**: aggregate `TopicResult` across students in a class to show the class-wide weak topics.
6. Add **spaced-repetition reminders**: schedule a re-test of each Strong topic 3, 7 and 14 days later.
7. **Increase diagnostic confidence**: generate more questions for topics marked "low confidence" automatically.

When you can do 3 and 4 and explain the results, you understand RAG better than most people who list it on a CV.
