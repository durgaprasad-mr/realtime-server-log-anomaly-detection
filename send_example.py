"""Post one synthetic anomalous window to a running LogPulse server."""

import json
import os
import sys
from urllib.error import URLError
from urllib.request import Request, urlopen

BASE = os.getenv("LOGPULSE_URL", "http://127.0.0.1:5050")
payload = {
    "service": "database",
    "lines": ["ERROR database connection timeout duration=850ms"] * 10,
}
req = Request(
    BASE.rstrip("/") + "/ingest",
    json.dumps(payload).encode(),
    {"Content-Type": "application/json"},
)
try:
    with urlopen(req, timeout=5) as response:
        result = json.load(response)
except URLError as exc:
    sys.exit(f"Could not reach LogPulse at {BASE} ({exc}). Start it first: python app.py --manual")
print("Score:", result["score"], result["reason"])
