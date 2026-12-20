"""Print whether the configured Gemini key and model answer (never prints the key)."""

from google import genai

from agent.config import load_settings

s = load_settings()
client = genai.Client(api_key=s.google_api_key)
try:
    r = client.models.generate_content(model=s.gemini_model, contents="Reply with the word ok.")
    print(f"{s.gemini_model}: OK -> {r.text.strip()[:40]!r}")
except Exception as e:
    print(f"{s.gemini_model}: FAILED -> {str(e)[:300]}")
