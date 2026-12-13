# Real-Time Server Log Anomaly Detection — LogPulse

Local academic prototype. Python 3.11–3.13 (tested on 3.13). Run commands from this folder:

```sh
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
# Run the activation line above for your OS without the #, then:
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5050. Stop with Ctrl+C. Internet is needed for initial dependency installation, not for the demo.

## Walkthrough

1. Watch simulated traffic update every two seconds. Select Database timeout → Simulate. Click a spike or incident to see the flagged window, component scores and context.
2. Confirm or dismiss the incident, then inspect All windows and filter by service. Pause freezes the display, not ingestion. Identical service/template alerts within 60 seconds of the newest grouped event share an incident. Its label follows the newest window; reviewing the group updates its current members. Feedback doesn't automatically retrain the model.
3. Stop the app. Run `python app.py --manual` for an independent database with no simulated stream. In another terminal run `python send_example.py`. This script demonstrates the JSON POST /ingest contract (10 nonempty lines and service gateway, worker or database). Connect a *synthetic* log producer by sending batches in the same format. Manual mode uses the same synthetic training baseline. Delete windows.sqlite or manual.sqlite while stopped to reset that history.

## Implementation

`detector.py`: Train on 350 normal synthetic windows at startup. Redact common sensitive patterns, replace numbers and use Drain3 with frozen templates at inference. Feature vector: error count, top frequency, template diversity, average duration and window size. Combine a maximum standardized deviation score (55%), Isolation Forest empirical percentile (25%) and proportion of rare adjacent template pairs (20%). Score ≥65 triggers display. This is an interpretable bigram model, not a neural sequence model. Scores are not probabilities. `app.py`: Flask + WebSocket /live + SQLite (last 5,000 windows; UI shows 90). Data is stored locally in plain text. Redaction is best effort only. No private data, real credentials or public hosting. Single local user, no authentication.

## Evaluation

`python evaluate.py` reproduces the simulated experiment in demo_results.txt. The holdout follows training and includes restarts labeled normal and faults labeled anomalous. `python evaluate.py data.jsonl` uses your chronological UTF-8 JSONL windows: each line is an object with `lines` (10 strings) and `label` (0 normal or 1 fault). Use normal windows from the first 70% to fit, test on the remainder. Keep two-second spacing for the false-window/hour conversion. Precision, recall, F1 and average precision (non-interpolated PR summary) are window-level. Median scoring time excludes collection and browser delivery. Not incident-level detection delay. Thresholds are illustrative. Repeated sequences may go undetected, and novel benign logs may trigger false alerts. Evaluate with independently labeled application data before drawing real conclusions.
