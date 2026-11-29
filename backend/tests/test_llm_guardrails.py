"""The LLM path, tested with a fake model. These tests check our guardrails,
not Gemini: invented citations and malformed questions must be rejected."""
from app import chat, quiz, rag_engine
from app.db_models import Topic
from app.rag_engine import RetrievedChunk
from app.schemas import LLMChatAnswer, LLMQuestion, LLMQuestionSet


class FakeLLM:
    model = "fake"

    def __init__(self, response):
        self.response = response
        self.prompts = []

    def generate_json(self, prompt, schema, temperature=0.2):
        self.prompts.append(prompt)
        return self.response


CHUNKS = [
    RetrievedChunk("a", "The Calvin cycle takes place in the stroma.", "Notes.pdf", "material", 5, "4.3 The Calvin Cycle", 0.8),
    RetrievedChunk("b", "Rubisco fixes carbon dioxide to RuBP.", "Notes.pdf", "material", 5, "4.3 The Calvin Cycle", 0.7),
]


def q(**kw):
    base = dict(type="mcq", question="Where does the Calvin cycle occur?", options=["Stroma", "Thylakoid", "Matrix", "Cytoplasm"],
                correct_answer="Stroma", explanation="Per [S1].", source_index=1, concept="Calvin cycle location")
    base.update(kw)
    return LLMQuestion(**base)


def test_invalid_citations_and_malformed_mcqs_are_dropped(monkeypatch):
    fake = FakeLLM(LLMQuestionSet(questions=[
        q(),                                              # valid
        q(source_index=9),                                # cites a source that doesn't exist
        q(options=["Stroma", "Thylakoid", "Matrix"]),     # only 3 options
        q(correct_answer="Mitochondrion"),                # answer not among options
        q(type="short", options=[], correct_answer="RuBP is carboxylated by rubisco.", source_index=2),
    ]))
    monkeypatch.setattr(rag_engine, "get_llm", lambda: fake)
    monkeypatch.setattr(quiz, "provider_name", lambda: "gemini:fake")

    out = quiz._llm_questions(Topic(name="Photosynthesis", subtopics=["Calvin cycle"]), CHUNKS, n=5)

    assert [o["qtype"] for o in out] == ["mcq", "short"]
    # citation comes from retrieval metadata, not from the model
    assert out[0]["source"].citation == "Notes.pdf, page 5, §4.3 The Calvin Cycle"
    assert out[1]["source"].id == "b"
    # the prompt contains only the retrieved excerpts and the grounding rules
    prompt = fake.prompts[0]
    assert "[S1]" in prompt and "[S2]" in prompt and "Use ONLY the numbered source excerpts" in prompt


def test_chat_maps_source_markers_to_metadata(monkeypatch):
    fake = FakeLLM(LLMChatAnswer(covered=True, answer="It happens in the stroma [S1], using rubisco [S2].", source_indices=[1]))
    monkeypatch.setattr(rag_engine, "get_llm", lambda: fake)
    monkeypatch.setattr(chat, "get_llm", lambda: fake)
    monkeypatch.setattr(chat, "retrieve", lambda *a, **k: CHUNKS)

    res = chat.answer(1, "Where is the Calvin cycle?", None, [])
    assert res["covered"]
    assert [s["index"] for s in res["sources"]] == [1, 2]  # [S2] in the text counts even if not listed


def test_chat_refuses_without_calling_llm_when_nothing_retrieved(monkeypatch):
    called = []
    monkeypatch.setattr(chat, "get_llm", lambda: called.append(1))
    monkeypatch.setattr(chat, "retrieve", lambda *a, **k: [])
    res = chat.answer(1, "What is the capital of France?", None, [])
    assert res["covered"] is False and not called
