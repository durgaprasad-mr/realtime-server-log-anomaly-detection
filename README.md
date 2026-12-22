# LogPulse — Real-Time Server Log Anomaly Detection

Your server logs already know something is wrong. LogPulse watches them as they arrive and flags the windows that look abnormal, with the exact log lines and the reason — before users start complaining.

[![CI](https://github.com/durgaprasad-mr/realtime-server-log-anomaly-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/durgaprasad-mr/realtime-server-log-anomaly-detection/actions/workflows/ci.yml)
![Python 3.11–3.13](https://img.shields.io/badge/python-3.11--3.13-0078D4?style=flat)
![License: MIT](https://img.shields.io/badge/license-MIT-green?style=flat)

## The dashboard

![LogPulse real-time dashboard: live anomaly timeline and open incidents](realtime-dashboard.png)

LogPulse reads log lines in windows of 10, learns what "normal" looks like for your services, and scores every new window from 0 to 100. Windows at or above the calibrated alert threshold (62 with the bundled baseline; read it from `GET /health`) become incidents, streamed to the dashboard over WebSockets as they arrive and grouped by service and pattern.

![LogPulse incident detail: score 95 window with the exact log lines and why it was flagged](realtime-incident-detail.png)

Open an incident to see the window that triggered it, which signals fired, and how they compared with baseline — error count, a repeated sequence, rare transitions, a latency shift. Mark it **Confirmed** or **Dismissed** and move on. History lives in a local SQLite file, secrets are redacted before storage, and there are no external services or API keys.

## Quick start

Needs **Python 3.12** (3.11–3.13 supported). The built-in simulator generates realistic traffic and faults, so the demo needs no log collector:

```bash
git clone https://github.com/durgaprasad-mr/realtime-server-log-anomaly-detection.git
cd realtime-server-log-anomaly-detection
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

On Windows (PowerShell), swap the last three lines for:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Or Docker:

```bash
docker build -t logpulse .
docker run -p 5050:5050 logpulse
```

Once the terminal says **Running on http://127.0.0.1:5050**, open [the local dashboard](http://127.0.0.1:5050/) in a browser on that same computer. Keep the terminal open while you use it; press **Ctrl+C** to stop. If port 5050 is taken, start on another with `PORT=5051`. For a remote server, use that environment's forwarded or hosted preview URL, set `HOST=0.0.0.0`, and set `ALLOWED_HOSTS` to your domain — but read the warning under [Known limits](#known-limits) first.

Then, in the dashboard:

1. Wait for **Connected** and watch the timeline update every two seconds.
2. Choose **Database timeout** or **Repeated sequence**, then click **Simulate**.
3. Open the incident, inspect its log lines and scoring signals, mark it **Confirmed** or **Dismissed**.
4. Switch to **All windows** to see normal traffic as well as alerts, and filter by service (`gateway`, `worker`, `database`).

## Sending your own logs

Start in manual mode (no simulator) and run the example sender in a second terminal:

```bash
.venv/bin/python app.py --manual
.venv/bin/python send_example.py
# Score: 100 Repeated transition: 9 occurrences vs baseline limit 3 · 100% rare transitions
```

Or post windows directly. Each window is one service (`gateway`, `worker`, or `database`) and exactly 10 nonempty log lines:

```bash
curl -X POST http://127.0.0.1:5050/ingest \
  -H "Content-Type: application/json" \
  -d '{"service":"database","lines":["ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms","ERROR database connection timeout duration=850ms"]}'
```

Response (abridged):

```json
{
  "score": 100,
  "threshold": 62,
  "stat": 100,
  "forest": 100,
  "sequence": 100,
  "reason": "Repeated transition: 9 occurrences vs baseline limit 3 · 100% rare transitions",
  "template": "ERROR database connection timeout duration=<n>ms",
  "service": "database"
}
```

`GET /health` returns service status, mode, and how many windows are stored.

### Training on your own normal logs

By default the baseline is synthetic. To train on known-normal windows from your system:

```bash
.venv/bin/python app.py --manual --baseline normal.jsonl
```

Supply at least 20 JSONL rows, each with a `lines` array of 10 strings; if you include a `label`, use `0`. Collect the baseline in the same service and log format you want to monitor — a baseline from a different format will produce meaningless scores. Demo and manual history are stored separately in `windows.sqlite` and `manual.sqlite`.

## How a window gets its score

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
2. **Template mining (Drain3)** — `ERROR database connection timeout duration=850ms` becomes `ERROR database connection timeout duration=<n>ms`, so the same event with different numbers counts as one pattern.
3. **Three scoring signals** over 8 features (error/warning counts, template repetition/diversity, log mean and log p95 latency, unseen templates, longest run of one template):
   - *Statistical* — robust median/MAD deviation from baseline, with per-feature scale floors so a zero-error baseline does not make one error line infinitely anomalous. p95 latency catches a few very slow lines that the mean would hide.
   - *Isolation Forest* — how isolated this window's feature vector is compared with normal training windows, percentile-ranked against training scores.
   - *Sequence* — smoothed transition surprise (`-log P(next template | current template)`), percentile-ranked against training windows and scaled by the share of rare transitions, plus a repeated-transition override for retry storms and stuck loops.
4. **Ensemble** — a weighted mean blended with the strongest single signal, so two quiet signals cannot veto one screaming one (a latency collapse with a normal template sequence, say), plus a transparent error-burst bonus: 2+ error lines in a window add 10 points. The alert threshold is calibrated from training scores (95th percentile + margin, clamped to 55–70), reported with every scored window, and read by the dashboard from the data instead of hard-coded.
5. **Dashboard** — Flask streams the latest 90 windows over a WebSocket; related alerts (same service + template within a minute) are grouped into one incident.

Combining three signals is deliberate: any one of them alone is noisy enough to page you for nothing.

## Evaluation

```bash
.venv/bin/python evaluate.py
```

Two synthetic splits (350 normal training windows, calibrated threshold 62), measured locally:

| split | precision | recall | F1 | ROC-AUC | PR-AUC | false windows | median scoring |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original (blatant simulator faults, 600 windows) | 0.933 | 1.000 | 0.966 | 0.999 | 0.996 | 10/460 normal | ~3.9 ms |
| Hard (normal noise vs subtle faults, 800 windows) | 0.920 | 1.000 | 0.958 | 0.981 | 0.973 | 35/400 normal | ~3.9 ms |

The hard split is the one to quote: normal windows include deploys, a single error or warning line, mild latency drift and cache-heavy traffic; faults are subtle (2–3 error lines, a novel template, a p95 latency spike, a repeated sequence, a diversity collapse). Per-kind alert rates are printed by the script and saved in [demo_results.txt](demo_results.txt) — cache-heavy normal traffic is the biggest false-alert source (20/68), the current weak spot. An earlier version of the detector scored F1 0.734 with 241/400 false alerts on a similar hard split; robust scaling, percentile-excess signal transforms and the calibrated threshold are what fixed that.

To evaluate your own chronological JSONL windows, run `evaluate.py data.jsonl`: label each window `0` for normal or `1` for anomalous, exactly 10 log lines per window. The script trains on normal windows in the first 70% and tests on the rest.

## Why I built this

LogPulse is our team college project.

The hardest part was false alerts. An earlier version scored F1 0.734 on the hard evaluation
split and flagged 241 of 400 normal windows — a detector that cries wolf gets ignored. Robust
median/MAD scaling, percentile-excess signal transforms, and a threshold calibrated from
training scores brought that to F1 0.958 with 35/400 false windows. The tradeoff I accepted:
windows are fixed at 10 lines with no time component, so a slow-burn fault spread across many
windows can stay under the threshold. Cache-heavy normal traffic is still the biggest
false-alert source (20/68) — that's the next thing to fix.

## Known limits

- The bundled metrics describe synthetic windows from the same simulator family the detector was tuned on. They show the pipeline works and behaves sensibly under normal noise, not production accuracy. Real accuracy needs independently labelled logs from your own system, and the baseline must match your log format and traffic mix — retrain when either drifts, because a deploy that changes log lines looks like a novel-template anomaly until it is in the baseline.
- Windows are fixed at 10 lines with no time component: a slow-burn fault spread thinly across many windows, or a fault in a service that logs rarely, can stay under the threshold.
- Redaction is best-effort pattern matching (tokens, JWTs, cloud keys, URL credentials, emails, IPs, query strings), not a guarantee. Treat stored logs as sensitive, keep private logs and credentials out of the demo, and do not expose the unauthenticated local app to the public internet as-is.

## Contributing

New simulator scenarios, log-format adapters, dashboard improvements, and scoring tests are all good entry points. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and the checks to run before opening a pull request. Tests (13):

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest tests -q
```

## License

MIT — see [LICENSE](LICENSE).
