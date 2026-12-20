"""Check every service key with a tiny read-only request. Prints status only, never keys."""

import base64
import json
import os
import urllib.error
import urllib.request

from dotenv import load_dotenv

load_dotenv()
E = os.environ.get


def get(name, url, headers):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print(f"{name:12} {r.status} OK")
    except urllib.error.HTTPError as e:
        print(f"{name:12} {e.code} {e.read()[:160]!r}")
    except Exception as e:
        print(f"{name:12} ERROR {e}")


get("Deepgram", "https://api.deepgram.com/v1/projects", {"Authorization": f"Token {E('DEEPGRAM_API_KEY', '')}"})
get("ElevenLabs", f"https://api.elevenlabs.io/v1/voices/{E('ELEVENLABS_VOICE_ID', '')}", {"xi-api-key": E("ELEVENLABS_API_KEY", "")})
get("Daily", "https://api.daily.co/v1/rooms?limit=1", {"Authorization": f"Bearer {E('DAILY_API_KEY', '')}"})
auth = base64.b64encode(f"{E('LANGFUSE_PUBLIC_KEY', '')}:{E('LANGFUSE_SECRET_KEY', '')}".encode()).decode()
get("Langfuse", f"{E('LANGFUSE_BASE_URL', 'https://cloud.langfuse.com').rstrip('/')}/api/public/projects", {"Authorization": f"Basic {auth}"})
get("Gemini", f"https://generativelanguage.googleapis.com/v1beta/models?pageSize=1&key={E('GOOGLE_API_KEY', '')}", {})
