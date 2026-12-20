"""Temporal holdout at two seconds per window. Optional chronological JSONL input."""

import random, sys, time, json, statistics
from sklearn.metrics import precision_recall_fscore_support, average_precision_score
from detector import Detector, sample


def experiment():
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        for number, row in enumerate(rows, 1):
            if (
                not isinstance(row, dict)
                or row.get("label") not in (0, 1)
                or not isinstance(row.get("lines"), list)
                or len(row["lines"]) != 10
            ):
                raise ValueError(
                    f"line {number}: each row needs label 0/1 and exactly 10 log lines"
                )
        split = int(0.7 * len(rows))
        training = [r["lines"] for r in rows[:split] if not r["label"]]
        test = rows[split:]
    else:
        rng = random.Random(543)
        training = [sample(rng) for _ in range(350)]
        test = []
        for i in range(600):
            kind = rng.choice(
                ["normal"] * 14
                + ["deploy", "slow", "timeout", "http", "memory", "sequence"]
            )
            test.append(
                dict(
                    lines=sample(rng, kind), label=int(kind not in ("normal", "deploy"))
                )
            )
    if len(training) < 20 or set(r["label"] for r in test) != {0, 1}:
        raise ValueError("Need 20+ normal training windows and both labels in test")
    detector = Detector(training)
    results = []
    times = []
    for r in test:
        t = time.perf_counter()
        results.append(detector.score(r["lines"]))
        times.append(1000 * (time.perf_counter() - t))
    truth = [r["label"] for r in test]
    print(
        f"Normal training: {len(training)} | Test: {len(test)} | Median full scoring: {statistics.median(times):.2f} ms"
    )
    print(
        "model       threshold precision recall F1   avg_precision false_windows/hour"
    )
    for name, threshold in [
        ("stat", 65),
        ("forest", 98),
        ("sequence", 65),
        ("score", 65),
    ]:
        scores = [r[name] for r in results]
        pred = [s >= threshold for s in scores]
        p, r, f, _ = precision_recall_fscore_support(
            truth, pred, average="binary", zero_division=0
        )
        false = sum(y == 0 and a for y, a in zip(truth, pred))
        print(
            f"{name:12} {threshold:5} {p:10.3f} {r:.3f} {f:.3f} {average_precision_score(truth,scores):10.3f} {false*1800/len(test):10.2f}"
        )


if __name__ == "__main__":
    experiment()
