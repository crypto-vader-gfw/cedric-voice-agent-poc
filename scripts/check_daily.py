"""Check the Daily API key's shape and whether Daily accepts it (never prints the key)."""

import os
import urllib.error
import urllib.request

from dotenv import load_dotenv

load_dotenv()
for name in ("DAILY_API_KEY", "PIPECAT_CLOUD_API_KEY"):
    k = os.environ.get(name, "")
    shape = {
        "length": len(k),
        "has_whitespace_or_quotes": any(c in k for c in " \t\"'"),
        "prefix": k[:3] + "…" if k.startswith(("pk_", "sk_")) else "(no pk_/sk_ prefix)",
        "same_as_other": k == os.environ.get("PIPECAT_CLOUD_API_KEY" if name == "DAILY_API_KEY" else "DAILY_API_KEY"),
    }
    print(name, shape)

key = os.environ.get("DAILY_API_KEY", "").strip()
req = urllib.request.Request("https://api.daily.co/v1/rooms?limit=1", headers={"Authorization": f"Bearer {key}"})
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        print("Daily REST:", r.status, "OK")
except urllib.error.HTTPError as e:
    print("Daily REST:", e.code, e.read()[:200])
