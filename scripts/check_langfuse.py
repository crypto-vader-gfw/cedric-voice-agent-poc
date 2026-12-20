"""Show recent Langfuse observations (names, timing) to confirm traces arrive. Never prints keys."""

import base64
import json
import os
import urllib.error
import urllib.request
from collections import Counter

from dotenv import load_dotenv

load_dotenv(".env")
base = os.environ.get("LANGFUSE_BASE_URL", "https://cloud.langfuse.com").rstrip("/")
auth = base64.b64encode(f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()).decode()


def get(path):
    req = urllib.request.Request(base + path, headers={"Authorization": f"Basic {auth}"})
    return json.load(urllib.request.urlopen(req, timeout=30))


for path in ("/api/public/v2/observations?limit=100", "/api/public/observations?limit=100"):
    try:
        data = get(path).get("data", [])
        break
    except urllib.error.HTTPError as e:
        print(path, e.code)
        data = []
print(f"{len(data)} recent observations")
print(Counter(o.get("name") for o in data).most_common(20))
times = sorted(str(o.get("startTime"))[:19] for o in data if o.get("startTime"))
if times:
    print("from", times[0], "to", times[-1])
