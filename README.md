# LogPulse — Real-Time Server Log Anomaly Detection

![Drain3 templates](https://img.shields.io/badge/Drain3-templates-black?style=flat)
![Isolation Forest detection](https://img.shields.io/badge/Isolation%20Forest-detection-b45309?style=flat)
![WebSockets live dashboard](https://img.shields.io/badge/WebSockets-live%20dashboard-2f6f5e?style=flat)
![Python 3.11-3.13](https://img.shields.io/badge/python-3.11--3.13-0078D4?style=flat)
![License MIT](https://img.shields.io/badge/license-MIT-green?style=flat)

**Your server logs already know something is wrong. LogPulse watches them live and tells you when a window of logs looks abnormal — before users start complaining.**

LogPulse takes log lines in small windows (10 lines at a time), learns what "normal" looks like for your services, and gives every new window an anomaly score from 0 to 100. Windows scoring at or above the **calibrated alert threshold** (62 with the bundled baseline; read it from `GET /health`) become incidents on a live dashboard, grouped by service and pattern, with the exact log lines and the reason they were flagged. You can mark each incident **Confirmed** or **Dismissed**.

![LogPulse realtime dashboard: live anomaly timeline and open incidents](realtime-dashboard.png)

![LogPulse incident detail: score 95 window with the exact log lines and why it was flagged](realtime-incident-detail.png)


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

### Train on your own normal logs

By default the baseline is synthetic. To train on known-normal windows from your system:

```bash
.venv/bin/python app.py --manual --baseline normal.jsonl
```

Supply at least 20 JSONL rows, each with a `lines` array of 10 strings. If you include a `label`, use `0`. Collect the baseline in the same service and log format you want to monitor — a baseline from a different format will produce meaningless scores.

Demo and manual history are stored separately in `windows.sqlite` and `manual.sqlite`. Keep private logs and credentials out of the demo. Redaction is best effort and the local app has no authentication, so do not expose it to the public internet as-is.

## How it works

![How LogPulse works: ingest, window, score, incident, review](how-it-works.gif)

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
3. **Three scoring signals** over 8 features (error/warning counts, template repetition/diversity, log mean and log p95 latency, unseen templates, longest run of one template):
   - *Statistical* — robust median/MAD deviation from baseline, with per-feature scale floors so a zero-error baseline does not make one error line infinitely anomalous. p95 latency catches a few very slow lines that the mean would hide.
   - *Isolation Forest* — how isolated this window's feature vector is compared with normal training windows, percentile-ranked against training scores.
   - *Sequence* — smoothed transition surprise (`-log P(next template | current template)`) percentile-ranked against training windows and scaled by the share of rare transitions, plus a repeated-transition override for retry storms and stuck loops.
4. **Ensemble** — a weighted mean blended with the strongest single signal (so two quiet signals cannot veto one screaming one, e.g. a latency collapse with a normal template sequence), plus a transparent error-burst bonus: 2+ error lines in a window add 10 points. The alert threshold is calibrated from training scores (95th percentile + margin, clamped to 55–70) and reported with every scored window; the dashboard reads it from the data instead of hard-coding a number.
5. **Dashboard** — Flask streams the latest 90 windows over a WebSocket; related alerts (same service + template within a minute) are grouped into one incident you can confirm or dismiss.

## Evaluate

```bash
.venv/bin/python evaluate.py
```

Two synthetic splits (350 normal training windows, calibrated threshold 62), measured locally:

| split | precision | recall | F1 | ROC-AUC | PR-AUC | false windows | median scoring |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original (blatant simulator faults, 600 windows) | 0.933 | 1.000 | 0.966 | 0.999 | 0.996 | 10/460 normal | ~3.9 ms |
| Hard (normal noise vs subtle faults, 800 windows) | 0.920 | 1.000 | 0.958 | 0.981 | 0.973 | 35/400 normal | ~3.9 ms |

The hard split is the one to quote: normal windows include deploys, a single error or warning line, mild latency drift and cache-heavy traffic; faults are subtle (2–3 error lines, a novel template, a p95 latency spike, a repeated sequence, a diversity collapse). Per-kind alert rates are printed by the script and saved in [demo_results.txt](demo_results.txt) — cache-heavy normal traffic is the biggest false-alert source (20/68), which is the honest weak spot. An earlier version of the detector scored F1 0.734 with 241/400 false alerts on a similar hard split; robust scaling, percentile-excess signal transforms and the calibrated threshold are what fixed that.

To evaluate your own chronological JSONL windows, run `evaluate.py data.jsonl`. Label each window `0` for normal or `1` for anomalous, with exactly 10 log lines per window. The script trains on normal windows in the first 70% and tests on the rest.

## Limitations

- The bundled metrics describe synthetic windows from the same simulator family the detector was tuned on. They prove the pipeline works and behaves sensibly under normal noise — not production accuracy. Real accuracy requires independently labelled logs from your own system, and the baseline must match your log format and traffic mix; retrain when either drifts (a deploy that changes log lines will look like a novel-template anomaly until it is in the baseline).
- Windows are fixed at 10 lines with no time component: a slow-burn fault spread thinly across many windows, or a fault in a service that logs rarely, can stay under the threshold.
- Redaction is best-effort pattern matching (tokens, JWTs, cloud keys, URL credentials, emails, IPs, query strings). It is not a guarantee — treat stored logs as sensitive, and do not expose the unauthenticated local app to the public internet.

## Tests

```bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest tests -q   # 13 tests
```

## Contributing

Issues and pull requests are welcome — new simulator scenarios, log-format adapters, dashboard improvements, and scoring tests are all good entry points. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and the checks to run before opening a pull request. If LogPulse catches a problem for you, a star helps other developers find it.

## License

MIT — see [LICENSE](LICENSE).
