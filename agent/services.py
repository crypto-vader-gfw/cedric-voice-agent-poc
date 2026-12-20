"""Service factories shared by the voice pipeline and the text test harness."""

from __future__ import annotations

from pipecat.services.google.llm import GoogleLLMService

from agent import prompts
from agent.config import Settings


def make_llm(settings: Settings) -> GoogleLLMService:
    return GoogleLLMService(
        api_key=settings.google_api_key,
        settings=GoogleLLMService.Settings(
            model=settings.gemini_model, temperature=0.3, system_instruction=prompts.ROLE
        ),
    )
