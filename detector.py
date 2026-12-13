import re, random
from collections import Counter
from itertools import pairwise
import numpy as np
from sklearn.ensemble import IsolationForest
from drain3 import TemplateMiner
from drain3.template_miner_config import TemplateMinerConfig

SERVICES = ["gateway", "worker", "database"]
FAULTS = {
    "timeout": "ERROR database connection timeout",
    "http": "ERROR HTTP 500 upstream unavailable",
    "memory": "WARN memory pressure high",
}
NORMAL = [
    "INFO request received",
    "INFO cache hit",
    "INFO query completed",
    "INFO response sent",
    "INFO queue polled",
    "INFO job finished",
]


def sample(rng, kind="normal"):
    lines = rng.choices(NORMAL, k=10)
    if kind in FAULTS:
        count = rng.randint(5, 9)
        lines[:count] = [FAULTS[kind]] * count
    if kind == "deploy":
        lines[0] = "INFO service restarted"
    if kind == "sequence":
        lines = ["INFO job finished", "INFO request received"] * 5
    return [
        f'{line} duration={rng.randint(800,1400) if kind=="slow" else rng.randint(5,150)}ms'
        for line in lines
    ]


def redact(line):
    line = re.sub(
        r"(?i)(authorization|cookie|password|secret|token|api[_-]?key|user(?:name|_id)?)\b[\s\x22\x27:=]+.*",
        r"\1=[hidden]",
        line,
    )
    return re.sub(
        r"\S+@\S+|\b(?:\d+\.){3}\d+\b|\?\S+|gh[pousr]_\w+|github_pat_\w+",
        "[hidden]",
        line,
    )[:350]


class Detector:
    def __init__(self, training=None):
        rng = random.Random(54)
        training = training or [sample(rng) for _ in range(350)]
        self.parser = TemplateMiner(config=TemplateMinerConfig())
        for lines in training:
            for line in lines:
                self.parser.add_log_message(self.normalize(line))
        self.transitions = Counter(
            pair for lines in training for pair in pairwise(self.templates(lines))
        )
        x = np.array([self.features(lines)[0] for lines in training])
        self.mean = x.mean(axis=0)
        self.std = x.std(axis=0).clip(0.1)
        self.model = IsolationForest(n_estimators=60, random_state=42).fit(x)
        self.reference = np.sort(-self.model.score_samples(x))

    def normalize(self, line):
        return re.sub(r"\d+", "<n>", redact(line))

    def templates(self, lines):
        return [
            (
                cluster.get_template()
                if (cluster := self.parser.match(self.normalize(line)))
                else self.normalize(line)
            )
            for line in lines
        ]

    def features(self, lines):
        names = self.templates(lines)
        counts = Counter(names)
        text = " ".join(lines)
        errors = sum(
            bool(
                re.search(
                    r"(?i)\b(error|fatal|exception|timeout|fail(?:ed)?|5\d\d)\b", line
                )
            )
            for line in lines
        )
        ms = [int(x) for x in re.findall(r"\b(\d{1,8})ms\b", text)]
        return [
            errors,
            counts.most_common(1)[0][1],
            len(counts),
            sum(ms) / max(len(ms), 1),
            len(lines),
        ], names

    def score(self, lines):
        x, names = self.features(lines)
        z = abs((np.array(x) - self.mean) / self.std)
        i = z.argmax()
        stat = min(100, round(float(max(z)) * 15))
        raw = -self.model.score_samples([x])[0]
        forest = round(100 * self.reference.searchsorted(raw) / len(self.reference))
        pairs = list(pairwise(names))
        seq = round(
            100 * sum(self.transitions[p] < 3 for p in pairs) / max(len(pairs), 1)
        )
        score = round(0.55 * stat + 0.25 * forest + 0.2 * seq)
        reason = [
            "Error count",
            "Template repetition",
            "Template diversity",
            "Mean latency (ms)",
            "Line count",
        ][i]
        return dict(
            stat=stat,
            forest=forest,
            sequence=seq,
            score=score,
            reason=f"{reason}: {x[i]:.1f} vs baseline {self.mean[i]:.1f} · {seq}% rare transitions",
            template=Counter(names).most_common(1)[0][0],
        )
