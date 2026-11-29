"""Pydantic models.

Two families:
  * API request bodies (what the frontend sends)
  * LLM output schemas (what we force Gemini to return as JSON)

LLM schemas avoid default values on purpose: Gemini's structured-output
mode rejects schemas with defaults, so every field is required.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

# ----------------------------- API requests --------------------------------


class LoginIn(BaseModel):
    email: str
    password: str


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=6)
    name: str = "Student"


class QuizCreateIn(BaseModel):
    topic_ids: list[int] | None = None
    per_topic: int = Field(2, ge=1, le=5)
    focus: str = Field("all", pattern="^(all|weak)$")


class AnswerIn(BaseModel):
    question_id: int
    response: str = ""


class SubmitIn(BaseModel):
    answers: list[AnswerIn]


class PlanIn(BaseModel):
    days: int = Field(ge=1, le=120)
    hours_per_day: float = Field(gt=0, le=16)


class ChatTurn(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    topic_id: int | None = None
    history: list[ChatTurn] = []


class InspectIn(BaseModel):
    query: str
    doc_types: list[str] = ["material"]
    k: int = Field(5, ge=1, le=20)


# ----------------------------- LLM outputs ---------------------------------


class LLMSubtopicTopic(BaseModel):
    name: str
    subtopics: list[str]


class LLMTopicMap(BaseModel):
    topics: list[LLMSubtopicTopic]


class LLMPastQuestions(BaseModel):
    questions: list[str]


class LLMQuestion(BaseModel):
    type: str = Field(description="'mcq' or 'short'")
    question: str
    options: list[str] = Field(description="Exactly 4 options for mcq; empty list for short")
    correct_answer: str = Field(description="For mcq: the exact text of the correct option. For short: a model answer.")
    explanation: str = Field(description="Why the correct answer is correct, based only on the source")
    source_index: int = Field(description="The [S#] number the question is based on")
    concept: str = Field(description="2-5 word name of the specific concept being tested")


class LLMQuestionSet(BaseModel):
    questions: list[LLMQuestion]


class LLMEvaluation(BaseModel):
    score: float = Field(description="0.0 to 1.0")
    verdict: str = Field(description="'correct', 'partial' or 'incorrect'")
    feedback: str = Field(description="Why the answer is right or wrong, citing the source")


class LLMTopicReason(BaseModel):
    topic_id: int
    reason: str


class LLMReasons(BaseModel):
    reasons: list[LLMTopicReason]


class LLMFocusNote(BaseModel):
    topic_id: int
    focus: str


class LLMFocusNotes(BaseModel):
    notes: list[LLMFocusNote]


class LLMChatAnswer(BaseModel):
    covered: bool = Field(description="False if the excerpts do not answer the question")
    answer: str = Field(description="Answer using [S#] markers after each claim")
    source_indices: list[int]
