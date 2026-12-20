from agent.config import load_settings


def test_defaults_when_env_empty():
    s = load_settings({})
    assert s.gemini_model == "gemini-3.5-flash-lite"
    assert (s.video_width, s.video_height, s.video_fps) == (1024, 640, 10)
    assert s.browser_headless is True
    assert not s.tracing_enabled
    assert "GOOGLE_API_KEY" in s.missing()


def test_env_values_are_typed():
    s = load_settings({"VIDEO_FPS": "6", "BROWSER_HEADLESS": "false", "LANGFUSE_PUBLIC_KEY": "p", "LANGFUSE_SECRET_KEY": "s"})
    assert s.video_fps == 6
    assert s.browser_headless is False
    assert s.tracing_enabled


def test_real_env_has_voice_keys():
    """The local .env must have every key the voice pipeline needs (values never printed)."""
    assert load_settings().missing() == []
