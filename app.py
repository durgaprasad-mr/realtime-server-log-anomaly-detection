import os, time, random, threading, sqlite3, json, argparse
from pathlib import Path
from flask import Flask, jsonify, request, abort
from flask_sock import Sock
from detector import Detector, redact, sample, valid_window, SERVICES, FAULTS

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=65536)
_allowed = os.getenv("ALLOWED_HOSTS", "").strip()
if _allowed:
    app.config["TRUSTED_HOSTS"] = [h.strip() for h in _allowed.split(",") if h.strip()]
elif os.getenv("HOST", "127.0.0.1") in ("127.0.0.1", "localhost"):
    # Local-only by default: reject unexpected Host headers. When binding to
    # 0.0.0.0 (Docker/hosting) set ALLOWED_HOSTS to your domain(s).
    app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1"]
sock = Sock(app)
lock = threading.RLock()
demo = True
baseline = None
if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--manual", action="store_true")
    cli.add_argument("--baseline", type=Path, help="JSONL file of known-normal log windows")
    args = cli.parse_args()
    demo = not args.manual
    if args.baseline:
        if demo:
            cli.error("--baseline requires --manual")
        try:
            with args.baseline.open(encoding="utf-8") as source:
                baseline = []
                for number, line in enumerate(source, 1):
                    if not line.strip():
                        continue
                    window = json.loads(line)
                    logs = window.get("lines") if isinstance(window, dict) else None
                    if not valid_window(logs) or window.get("label", 0) != 0:
                        raise ValueError(f"line {number} must contain 10 normal log lines")
                    baseline.append(logs)
        except (OSError, ValueError) as exc:
            cli.error(f"invalid baseline: {exc}")
        if len(baseline) < 20:
            cli.error("provide at least 20 normal windows")
store = "windows.sqlite" if demo else "manual.sqlite"
db = sqlite3.connect(Path(__file__).with_name(store), check_same_thread=False)
db.execute(
    "create table if not exists history(id integer primary key, data text, review text)"
)
model = Detector(baseline)


@app.before_request
def local():
    scheme = "https" if request.scheme in ("https", "wss") else "http"
    if request.headers.get("Origin") not in (None, f"{scheme}://{request.host}"):
        abort(403)


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/health")
def health():
    with lock:
        count = db.execute("select count(*) from history").fetchone()[0]
    return dict(
        status="ok", demo=demo, windows=count, services=SERVICES,
        alert_threshold=model.alert_threshold,
    )


def ingest(service, lines, at=None):
    start = time.perf_counter()
    lines = [redact(s) for s in lines]
    with lock, db:
        row = model.score(lines)
        row.update(
            service=service,
            lines=lines,
            time=at or time.time(),
            ms=round((time.perf_counter() - start) * 1000, 2),
        )
        cur = db.execute(
            "insert into history(data,review) values(?,'Open')", (json.dumps(row),)
        )
        db.execute("delete from history where id<=?", (cur.lastrowid - 5000,))
        return dict(row, id=cur.lastrowid)


def state():
    with lock:
        rows = [
            dict(json.loads(data), id=i, review=r)
            for i, data, r in db.execute(
                "select * from history order by id desc limit 90"
            )
        ]
    return dict(rows=rows, demo=demo)


@sock.route("/live")
def stream(ws):
    last = None
    while ws.connected:
        data = state()
        if data != last:
            ws.send(json.dumps(data))
            last = data
        time.sleep(0.45)


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def json_error(error):
    return jsonify(error=error.description or error.name), error.code


@app.post("/ingest")
def receive():
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or d.get("service") not in SERVICES:
        abort(400, description=f"service must be one of {SERVICES}")
    lines = d.get("lines")
    if not valid_window(lines):
        abort(400, description="lines must be exactly 10 non-empty strings (max 2000 chars each)")
    return ingest(d["service"], lines)


@app.post("/review/<int:i>/<status>")
def review(i, status):
    if not request.is_json or status not in ["Confirmed", "Dismissed", "Open"]:
        abort(400)
    with lock, db:
        cur = db.execute("update history set review=? where id=?", (status, i))
        if cur.rowcount == 0:
            abort(404)
    return {"ok": True}


@app.post("/simulate/<kind>")
def inject(kind):
    if (
        not demo
        or not request.is_json
        or kind not in [*FAULTS, "slow", "sequence", "deploy"]
    ):
        abort(400)
    return ingest("database" if kind == "timeout" else "gateway", sample(random, kind))


def replay():
    while True:
        time.sleep(2)
        ingest(
            random.choice(SERVICES),
            sample(
                random,
                random.choice(list(FAULTS)) if random.random() < 0.055 else "normal",
            ),
        )


def start_demo():
    if not state()["rows"]:
        rng = random.Random(45)
        for i in range(70):
            ingest(
                rng.choice(SERVICES),
                sample(
                    rng,
                    {11: "timeout", 32: "http", 50: "slow", 62: "memory"}.get(
                        i, "normal"
                    ),
                ),
                time.time() - 2 * (69 - i),
            )
    threading.Thread(target=replay, daemon=True).start()


if __name__ == "__main__":
    if demo:
        start_demo()
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5050")),
        threaded=True,
    )
