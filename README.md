# Real-Time Server Log Anomaly Detection

**LogPulse** monitors a live log stream, scores unusual windows, and groups related alerts into incidents. The built-in simulator lets you demonstrate the full workflow without a log collector or external service.

![Platform macOS](https://img.shields.io/badge/platform-macOS-black?style=flat)
![Platform Windows](https://img.shields.io/badge/platform-Windows-0078D4?style=flat)
![Platform Linux](https://img.shields.io/badge/platform-Linux-555555?style=flat)
![Python 3.11 to 3.13](https://img.shields.io/badge/python-3.11%20to%203.13-0078D4?style=flat)

## Run LogPulse

Install **Python 3.12** (3.11–3.13 are supported), then open a terminal in the folder containing `app.py` and `requirements.txt`.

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

Once the terminal says **Running on http://127.0.0.1:5050**, open [the local dashboard](http://127.0.0.1:5050/) in a browser on that same computer. Keep the terminal open while you use the app. Press **Ctrl+C** to stop it.

If the browser says the connection was refused, check whether the server started and read the first error in the terminal. If port 5050 is already in use, check whether another LogPulse instance is running. For a server running remotely, use that environment’s forwarded or hosted preview URL. GitHub serves this README and the source files. The dashboard requires the running Python process.

## Try the dashboard

1. Wait for **Connected** and watch the timeline update.
2. Choose **Database timeout** or **Repeated sequence**, then click **Simulate**.
3. Open the incident to inspect its log lines and scoring signals. Mark it **Confirmed** or **Dismissed**.
4. Switch to **All windows** to see normal traffic as well as alerts.

![LogPulse dashboard with a live timeline and incident list](preview.png)

## Use your own log format

Start the app with `app.py --manual`, using the virtual environment’s Python from the setup steps. In a second terminal, use the same Python to run `send_example.py`. It posts a synthetic window to `POST /ingest` and prints the result. Each window has a service (`gateway`, `worker`, or `database`) and exactly 10 nonempty log lines.

To train on known-normal windows, start with `app.py --manual --baseline normal.jsonl`. Supply at least 20 JSONL rows, each with a `lines` array of 10 strings. If you include a `label`, use `0`. Collect the baseline in the same service and log format you want to monitor.

Demo and manual history are stored separately in `windows.sqlite` and `manual.sqlite`. Keep private logs and credentials out of the demo. Redaction is best effort and the local app has no authentication.

## How it works

Drain3 parses log templates. Statistical features track errors, warnings, latency, and template frequency. Isolation Forest measures how unusual each window looks against the baseline. Sequence scoring detects rare or unusually frequent pairs of adjacent templates. Flask streams scores to the dashboard over WebSockets, and SQLite stores history and incident reviews.

## Evaluate

Run `evaluate.py` with the virtual environment’s Python to reproduce the synthetic benchmark in [demo_results.txt](demo_results.txt). To evaluate your own chronological JSONL windows, run `evaluate.py data.jsonl`. Label each window `0` for normal or `1` for anomalous. The script trains on normal windows in the first 70% and tests on the rest. Use two-second windows for the reported false-alerts-per-hour conversion. The bundled metrics describe synthetic windows. Production accuracy requires independently labeled logs.
