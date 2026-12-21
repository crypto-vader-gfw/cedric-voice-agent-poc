"""Service factories shared by the voice pipeline and the text test harness."""

from __future__ import annotations

from pipecat.services.google.llm import GoogleLLMService, GoogleThinkingConfig

from agent import prompts
from agent.config import Settings


def make_llm(settings: Settings) -> GoogleLLMService:
    return GoogleLLMService(
        api_key=settings.google_api_key,
        settings=GoogleLLMService.Settings(
            model=settings.gemini_model, temperature=0.3, system_instruction=prompts.ROLE,
            # Thinking off: ~1 s to first word on gemini-3.5-flash (vs 3-4 s with default thinking).
            thinking=GoogleThinkingConfig(thinking_budget=0),
        ),
    )
