# Contributing to LogPulse

Thanks for helping improve LogPulse.

## Setup

```bash
git clone https://github.com/durgaprasad-mr/realtime-server-log-anomaly-detection.git
cd realtime-server-log-anomaly-detection
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pytest
.venv/bin/python app.py
```

Open http://127.0.0.1:5050/ and try the **Simulate** scenarios.

## Before opening a pull request

1. Run the tests: `.venv/bin/python -m pytest tests -q`
2. Run the benchmark: `.venv/bin/python evaluate.py` — the ensemble score should stay at F1 1.000 on the synthetic benchmark, or explain the change.
3. Keep changes focused: one fix or feature per pull request.
4. Never commit real logs, credentials, `*.sqlite` files, or `.env` files.

## Good first contributions

- New simulator scenarios (for example a retry storm or a slow-query cascade).
- A log-format adapter that converts a common format into 10-line windows.
- Dashboard accessibility or mobile-layout improvements.
- Tests for `detector.py` scoring signals.

## Reporting bugs

Include your Python version, the exact command you ran, the full error output, and — if it is a scoring issue — a synthetic 10-line window that reproduces it. Do not paste private production logs.
