# LogPulse — Real-Time Server Log Anomaly Detection

**Your server logs already know something is wrong. LogPulse watches them live and tells you when a window of logs looks abnormal — before users start complaining.**

LogPulse takes log lines in small windows (10 lines at a time), learns what "normal" looks like for your services, and gives every new window an anomaly score from 0 to 100. Windows scoring **65 or more** become incidents on a live dashboard, grouped by service and pattern, with the exact log lines and the reason they were flagged. You can mark each incident **Confirmed** or **Dismissed**.

![LogPulse dashboard with a live timeline and incident list](preview.png)

![Platform macOS](https://img.shields.io/badge/platform-macOS-black?style=flat)
![Platform Windows](https://img.shields.io/badge/platform-Windows-0078D4?style=flat)
![Platform Linux](https://img.shields.io/badge/platform-Linux-555555?style=flat)
![Python 3.11 to 3.13](https://img.shields.io/badge/python-3.11%20to%203.13-0078D4?style=flat)
![License MIT](https://img.shields.io/badge/license-MIT-green?style=flat)
![GitHub stars](https://img.shields.io/github/stars/durgaprasad-mr/realtime-server-log-anomaly-detection?style=flat)
![GitHub issues](https://img.shields.io/github/issues/durgaprasad-mr/realtime-server-log-anomaly-detection?style=flat)
![Last commit](https://img.shields.io/github/last-commit/durgaprasad-mr/realtime-server-log-anomaly-detection?style=flat)

## Why LogPulse

- **Live, not batch** — scores stream to the dashboard over WebSockets as windows arrive; no waiting for a nightly report.
- **Explains itself** — every alert says *why*: error count vs baseline, a repeated log sequence, rare transitions, latency shift.
- **Three signals, one score** — statistical deviation, an Isolation Forest model, and log-sequence analysis are combined, so one noisy signal does not page you.
- **Demo in one command** — a built-in simulator generates realistic traffic and faults (database timeout, HTTP 500 burst, memory pressure, slow responses, repeated sequence) with no log collector needed.
- **Your logs stay local** — history is stored in a local SQLite file, secrets are redacted before storage, and there are no external services or API keys.

## Quick start

```bash
git clone https://github.com/durgaprasad-mr/realtime-server-log-anomaly-detection.git
cd realtime-server-log-anomaly-detection
```

Install **Python 3.12** (3.11–3.13 are supported), then:

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

### macOS or Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

### Docker

```bash
docker build -t logpulse .
docker run -p 5050:5050 logpulse
```

Once the terminal says **Running on http://127.0.0.1:5050**, open [the local dashboard](http://127.0.0.1:5050/) in a browser on that same computer. Keep the terminal open while you use the app. Press **Ctrl+C** to stop it.

If the browser says the connection was refused, check whether the server started and read the first error in the terminal. If port 5050 is already in use, check whether another LogPulse instance is running, or start on another port with `PORT=5051`. For a server running remotely, use that environment's forwarded or hosted preview URL, set `HOST=0.0.0.0`, and set `ALLOWED_HOSTS` to your domain. GitHub serves this README and the source files; the dashboard requires the running Python process.

## Try the dashboard

1. Wait for **Connected** and watch the timeline update every two seconds.
2. Choose **Database timeout** or **Repeated sequence**, then click **Simulate**.
3. Open the incident to inspect its log lines and scoring signals. Mark it **Confirmed** or **Dismissed**.
4. Switch to **All windows** to see normal traffic as well as alerts.
5. Filter by service (`gateway`, `worker`, `database`) to focus on one part of your system.

## Send your own logs

Start the app in manual mode (no simulator):

```bash
.venv/bin/python app.py --manual
```

In a second terminal, run the example sender:

```bash
.venv/bin/python send_example.py
# Score: 100 Repeated transition: 9 occurrences vs baseline limit 3 · 100% rare transitions
```

Or post windows directly to the API. Each window is one service (`gateway`, `worker`, or `database`) and exactly 10 nonempty log lines:

```bash
curl -X POST http://127.0.0.1:5050/ingest \
  -H "Content-Type: application/json" \
  -d '{"service":"database","lines":["ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms"]}'
```

Response (abridged):

```json
{
  "score": 100,
  "stat": 100,
  "forest": 100,
  "sequence": 100,
  "reason": "Repeated transition: 9 occurrences vs baseline limit 3 · 100% rare transitions",
  "template": "ERROR database connection timeout duration=<n>ms",
  "service": "database"
}
```

`GET /health` returns service status, mode, and how many windows are stored.

### Train on your own normal logs

By default the baseline is synthetic. To train on known-normal windows from your system:

```bash
.venv/bin/python app.py --manual --baseline normal.jsonl
```

Supply at least 20 JSONL rows, each with a `lines` array of 10 strings. If you include a `label`, use `0`. Collect the baseline in the same service and log format you want to monitor — a baseline from a different format will produce meaningless scores.

Demo and manual history are stored separately in `windows.sqlite` and `manual.sqlite`. Keep private logs and credentials out of the demo. Redaction is best effort and the local app has no authentication, so do not expose it to the public internet as-is.

## How it works

```mermaid
flowchart LR
    A[Log windows<br/>10 lines each] --> B[Redaction<br/>secrets, emails, IPs]
    B --> C[Drain3 template mining<br/>log line → template]
    C --> D[Statistical features<br/>errors, warnings, latency]
    C --> E[Isolation Forest<br/>unusual vs baseline]
    C --> F[Sequence scoring<br/>rare / repeated transitions]
    D --> G[Ensemble score 0–100]
    E --> G
    F --> G
    G --> H[SQLite history]
    G --> I[Live dashboard<br/>WebSocket stream]
    I --> J[Incidents grouped<br/>confirm / dismiss]
```

1. **Redaction** — tokens, passwords, emails, IPs and query strings are stripped before anything is stored or scored.
2. **Template mining (Drain3)** — `ERROR database connection timeout duration=850ms` becomes the template `ERROR database connection timeout duration=<n>ms`, so the same event with different numbers counts as one pattern.
3. **Three scoring signals:**
   - *Statistical* — how far error count, warning count, template repetition/diversity and mean latency sit from the baseline mean.
   - *Isolation Forest* — how isolated this window's feature vector is compared with normal training windows.
   - *Sequence* — how many adjacent template pairs are rare in the baseline, and whether one transition repeats far more than normal (a retry storm or stuck loop).
4. **Ensemble** — `score = 0.55·statistical + 0.25·forest + 0.20·sequence`, with a repeated-sequence override. Scores of 65+ are alerts; 85+ are shown as High.
5. **Dashboard** — Flask streams the latest 90 windows over a WebSocket; related alerts (same service + template within a minute) are grouped into one incident you can confirm or dismiss.

## Evaluate

```bash
.venv/bin/python evaluate.py
```

Synthetic benchmark (350 normal training windows, 600 test windows, alert threshold 65):

| model | precision | recall | F1 | false windows/hour |
| --- | ---: | ---: | ---: | ---: |
| Statistical | 1.000 | 0.736 | 0.848 | 0.00 |
| Isolation Forest | 0.918 | 0.636 | 0.751 | 24.00 |
| Sequence | 1.000 | 0.686 | 0.814 | 0.00 |
| **Ensemble score** | **1.000** | **1.000** | **1.000** | **0.00** |

Median scoring time is about 3 ms per window. Full output is in [demo_results.txt](demo_results.txt).

To evaluate your own chronological JSONL windows, run `evaluate.py data.jsonl`. Label each window `0` for normal or `1` for anomalous, with exactly 10 log lines per window. The script trains on normal windows in the first 70% and tests on the rest. Use two-second windows for the reported false-alerts-per-hour conversion.

**Honest limitation:** the bundled metrics describe synthetic windows generated by the same simulator family the detector was tuned on. They prove the pipeline works end to end, not production accuracy. Real accuracy requires independently labeled logs from your own system, and the baseline must match your log format.

## Tests

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest tests -q
```

## Contributing

Issues and pull requests are welcome — new simulator scenarios, log-format adapters, dashboard improvements, and scoring tests are all good entry points. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and the checks to run before opening a pull request. If LogPulse catches a problem for you, a star helps other developers find it.

## License

MIT — see [LICENSE](LICENSE).
