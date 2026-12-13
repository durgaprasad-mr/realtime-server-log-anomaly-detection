import json
from urllib.request import Request, urlopen

payload = {
    "service": "database",
    "lines": ["ERROR database connection timeout duration=850ms"] * 10,
}
req = Request(
    "http://127.0.0.1:5050/ingest",
    json.dumps(payload).encode(),
    {"Content-Type": "application/json"},
)
with urlopen(req, timeout=5) as response:
    result = json.load(response)
    print("Score:", result["score"], result["reason"])
