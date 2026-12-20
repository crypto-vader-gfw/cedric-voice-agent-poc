"""Settings loaded from the environment (and .env locally). See spec section 3."""

from __future__ import annotations

import os
from dataclasses import dataclass, fields

from dotenv import load_dotenv

REQUIRED_FOR_VOICE = ("GOOGLE_API_KEY", "DEEPGRAM_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID")


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    google_api_key: str = ""
    deepgram_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    daily_api_key: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    browser_channel: str = "chrome"
    browser_headless: bool = True
    video_width: int = 1280
    video_height: int = 800
    video_fps: int = 10
    video_jpeg_quality: int = 82
    video_bitrate: int = 2_500_000
    gemini_model: str = "gemini-3.5-flash-lite"
    call_max_seconds: int = 600
    idle_prompt_seconds: int = 45
    idle_end_seconds: int = 90
    espo_url: str = "https://demo.us.espocrm.com"

    @property
    def tracing_enabled(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)

    def missing(self, names: tuple[str, ...] = REQUIRED_FOR_VOICE) -> list[str]:
        """Names of required variables that are empty."""
        return [n for n in names if not getattr(self, n.lower())]


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """Build Settings from `env` (defaults to os.environ after loading .env)."""
    if env is None:
        load_dotenv(override=False)
        env = dict(os.environ)
    values: dict[str, object] = {}
    for f in fields(Settings):
        raw = env.get(f.name.upper())
        if raw is None or raw == "":
            continue
        if f.type == "bool":
            values[f.name] = _bool(raw)
        elif f.type == "int":
            values[f.name] = int(raw)
        else:
            values[f.name] = raw
    return Settings(**values)
