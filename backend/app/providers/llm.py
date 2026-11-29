"""LLM provider. Returns None in offline mode; callers then use deterministic
fallbacks. Every caller is written as:

    llm = get_llm()
    if llm: ...ask the model...
    else:   ...heuristic path...

so the app always works, with or without an API key.
"""
from __future__ import annotations

import logging
import time
from functools import lru_cache
from typing import TypeVar

from pydantic import BaseModel

from ..config import settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

SYSTEM_INSTRUCTION = (
    "You are GapFinder, a diagnostic study assistant. You only work from the source "
    "excerpts or data you are given in the prompt. You never add facts from general knowledge."
)


class GeminiLLM:
    name = "gemini"

    def __init__(self, api_key: str, model: str):
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model

    def _call(self, prompt: str, config) -> object:
        # Retry transient failures (rate limits, overloaded model) with backoff.
        delay = 2.0
        for attempt in range(3):
            try:
                return self.client.models.generate_content(model=self.model, contents=prompt, config=config)
            except Exception as exc:  # SDK raises several error types
                msg = str(exc)
                transient = any(code in msg for code in ("429", "500", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
                if attempt == 2 or not transient:
                    raise
                log.warning("Gemini transient error (%s); retrying in %.0fs", msg[:80], delay)
                time.sleep(delay)
                delay *= 2
        raise RuntimeError("unreachable")

    def generate_json(self, prompt: str, schema: type[T], temperature: float = 0.2) -> T:
        from google.genai import types

        resp = self._call(
            prompt,
            types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=temperature,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, schema):
            return parsed
        return schema.model_validate_json(resp.text)  # raises if the model broke the schema

    def generate_text(self, prompt: str, temperature: float = 0.3) -> str:
        from google.genai import types

        resp = self._call(
            prompt,
            types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION, temperature=temperature),
        )
        return (resp.text or "").strip()


@lru_cache(maxsize=1)
def get_llm() -> GeminiLLM | None:
    if settings.llm_provider == "offline":
        return None
    if settings.gemini_api_key:
        log.info("LLM: Gemini (%s)", settings.gemini_model)
        return GeminiLLM(settings.gemini_api_key, settings.gemini_model)
    if settings.llm_provider == "gemini":
        raise RuntimeError("LLM_PROVIDER=gemini but GEMINI_API_KEY is not set")
    log.info("LLM: none (offline mode)")
    return None


def provider_name() -> str:
    llm = get_llm()
    return f"gemini:{llm.model}" if llm else "offline"
