"""LogPulse detector: Drain3 templates + robust statistics + Isolation
Forest + sequence surprise, combined into one 0-100 score.

Design notes (the parts that matter in an interview):
- Features are compared with the baseline using median/MAD robust scaling
  with per-feature scale floors, so a baseline with zero errors does not
  make a single error line look infinitely anomalous.
- Latency uses log(mean) and log(p95): a couple of 4s lines in a window of
  50ms lines move p95 long before they move the mean.
- Sequence scoring uses smoothed transition surprise
  (-log P(next template | current template)) averaged over the window and
  percentile-ranked against training windows, instead of a binary
  "rare transition" count.
- The alert threshold is calibrated from training scores (95th percentile
  plus a margin, clamped) and reported with every score, rather than being
  a magic constant. The floor is 55 and the cap 75; the dashboard reads the
  threshold from each scored window instead of hard-coding it.
"""

import math
import random
import re
from collections import Counter
from itertools import pairwise

import numpy as np
from drain3 import TemplateMiner
from drain3.template_miner_config import TemplateMinerConfig
from sklearn.ensemble import IsolationForest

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
ERROR_PATTERN = re.compile(
    r"\b(?:error|fatal|exception|timeout|fail(?:ed|ure)?|panic|crash(?:ed)?)\b"
    r"|\b(?:http\s+|status(?:_code)?\s*[:=]\s*)5\d\d\b",
    re.IGNORECASE,
)
WARNING_PATTERN = re.compile(r"\bwarn(?:ing)?\b", re.IGNORECASE)
FEATURE_NAMES = [
    "Error count",
    "Warning count",
    "Template repetition",
    "Template diversity",
    "Mean latency (log ms)",
    "p95 latency (log ms)",
    "Unseen templates",
    "Longest run of one template",
]
# Minimum scale per feature: prevents divide-by-near-zero when a baseline
# feature is constant (e.g. zero errors in every training window).
_SCALE_FLOORS = np.array([0.5, 0.5, 0.8, 0.8, 0.4, 0.4, 0.8, 0.8])


def valid_window(lines):
    return (
        isinstance(lines, list)
        and len(lines) == 10
        and all(isinstance(line, str) and line.strip() and len(line) <= 2000 for line in lines)
    )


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


_SECRET_PATTERNS = [
    (re.compile(r"(://)[^/@\s]+@"), r"\1[hidden]@"),  # URL credentials first
    (re.compile(r"(?i)(authorization)\b[\s\"':=]+(?:bearer\s+)?[^\s\"',;]+"), r"\1=[hidden]"),
    (re.compile(r"(?i)(cookie|password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|user(?:name|_id)?)\b[\s\"':=]+[^\s\"',;]+"), r"\1=[hidden]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]+"), "Bearer [hidden]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[hidden]"),  # JWT
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[hidden]"),  # AWS access key id
    (re.compile(r"gh[pousr]_\w+|github_pat_\w+|sk-[A-Za-z0-9]{16,}"), "[hidden]"),
    (re.compile(r"\S+@\S+|\b(?:\d+\.){3}\d+\b|\?\S+"), "[hidden]"),
]


def redact(line):
    """Best-effort secret removal before storage/scoring. Not a guarantee:
    treat stored logs as sensitive regardless."""
    for pattern, replacement in _SECRET_PATTERNS:
        line = pattern.sub(replacement, line)
    return line[:350]


class Detector:
    def __init__(self, training=None):
        rng = random.Random(54)
        training = training or [sample(rng) for _ in range(350)]
        if len(training) < 5:
            raise ValueError("need at least 5 normal training windows")
        config = TemplateMinerConfig()
        config.drain_sim_th = 0.8
        self.parser = TemplateMiner(config=config)
        self._template_cache = {}
        for lines in training:
            for line in lines:
                self.parser.add_log_message(self.normalize(line))
        # Template each training window once; reuse for transitions,
        # repetition limits and feature extraction.
        train_templates = [self.templates(lines) for lines in training]
        self.known_templates = {t for names in train_templates for t in names}
        self.transitions = Counter(
            pair for names in train_templates for pair in pairwise(names)
        )
        self.transition_totals = Counter(
            a for names in train_templates for a, _ in pairwise(names)
        )
        repetitions = [
            max(Counter(pairwise(names)).values(), default=0)
            for names in train_templates
        ]
        self.sequence_limit = int(np.quantile(repetitions, 0.995, method="higher"))
        surprises = [self._surprise(names) for names in train_templates]
        self.surprise_reference = np.sort(surprises)
        x = np.array(
            [self._features(lines, names) for lines, names in zip(training, train_templates)],
            dtype=float,
        )
        self.median = np.median(x, axis=0)
        mad = np.median(np.abs(x - self.median), axis=0) * 1.4826
        self.scale = np.maximum(mad, _SCALE_FLOORS)
        # Kept for backwards-compatible introspection / reason strings.
        self.mean = x.mean(axis=0)
        self.std = self.scale
        self.model = IsolationForest(
            n_estimators=80, contamination=0.02, random_state=42
        ).fit(x)
        self.reference = np.sort(-self.model.score_samples(x))
        train_scores = sorted(self.score(lines)["score"] for lines in training)
        calibrated = train_scores[int(0.95 * len(train_scores)) - 1] + 4
        self.alert_threshold = int(min(70, max(55, calibrated)))

    def normalize(self, line):
        return re.sub(r"\d+", "<n>", redact(line))

    def templates(self, lines):
        out = []
        for line in lines:
            key = self.normalize(line)
            cached = self._template_cache.get(key)
            if cached is None:
                cluster = self.parser.match(key)
                cached = cluster.get_template() if cluster else key
                if len(self._template_cache) < 5000:
                    self._template_cache[key] = cached
            out.append(cached)
        return out

    def _surprise(self, names):
        """Mean -log P(next|current) with add-0.5 smoothing."""
        pairs = list(pairwise(names))
        if not pairs:
            return 0.0
        vocab = max(len(self.known_templates), 2)
        total = 0.0
        for a, b in pairs:
            p = (self.transitions[(a, b)] + 0.5) / (
                self.transition_totals[a] + 0.5 * vocab
            )
            total += -math.log(p)
        return total / len(pairs)

    def _features(self, lines, names):
        counts = Counter(names)
        text = " ".join(lines)
        errors = sum(bool(ERROR_PATTERN.search(line)) for line in lines)
        warnings = sum(bool(WARNING_PATTERN.search(line)) for line in lines)
        ms = [int(v) for v in re.findall(r"\b(\d{1,8})ms\b", text)]
        if ms:
            mean_latency = math.log1p(sum(ms) / len(ms))
            p95_latency = math.log1p(float(np.percentile(ms, 95)))
        else:
            mean_latency = p95_latency = 0.0
        longest_run = run = 1
        for a, b in pairwise(names):
            run = run + 1 if a == b else 1
            longest_run = max(longest_run, run)
        return [
            errors,
            warnings,
            counts.most_common(1)[0][1],
            len(counts),
            mean_latency,
            p95_latency,
            sum(1 for t in set(names) if t not in self.known_templates),
            longest_run,
        ]

    def features(self, lines):
        names = self.templates(lines)
        return self._features(lines, names), names

    def score(self, lines):
        if (
            not isinstance(lines, list)
            or not 1 <= len(lines) <= 100
            or not all(isinstance(line, str) and line.strip() for line in lines)
        ):
            raise ValueError("lines must be a list of 1-100 non-empty strings")
        x, names = self.features(lines)
        x = np.array(x, dtype=float)
        z = np.abs((x - self.median) / self.scale)
        # Statistical score from the two largest deviations, saturating
        # smoothly instead of clipping at a hard 100 for one odd feature.
        top = np.sort(z)[-2:]
        stat = round(100 * (1 - math.exp(-float(top.mean()) / 2.5)))
        i = int(z.argmax())
        raw = -self.model.score_samples([x])[0]
        forest_pct = 100 * self.reference.searchsorted(raw) / len(self.reference)
        # Percentiles are uniform on normal data by construction; only the
        # excess above the 70th percentile is evidence of an anomaly.
        forest = round(max(0.0, (forest_pct - 70) / 30 * 100))
        pairs = Counter(pairwise(names))
        surprise = self._surprise(names)
        seq_pct = round(
            100 * self.surprise_reference.searchsorted(surprise)
            / len(self.surprise_reference)
        )
        repeated = max(pairs.values(), default=0)
        excess = max(0, repeated - self.sequence_limit)
        repetition_score = min(100, 45 + 12 * excess) if excess else 0
        # Surprise percentile alone saturates on any unseen template (one
        # error line in an otherwise normal window). Scale it by how much
        # of the window is actually made of rare transitions.
        rare_fraction = (
            sum(n for pair, n in pairs.items() if self.transitions[pair] < 3)
            / max(len(names) - 1, 1)
        )
        seq_excess = max(0.0, (seq_pct - 70) / 30 * 100)
        seq = max(
            round(seq_excess * min(1.0, rare_fraction * 2.5)), repetition_score
        )
        # Blend the weighted mean with the strongest single signal: a pure
        # average lets two quiet signals veto one screaming one (e.g. a
        # latency collapse with a perfectly normal template sequence).
        weighted = 0.5 * stat + 0.2 * forest + 0.3 * seq
        score = round(0.6 * weighted + 0.4 * max(stat, forest, seq))
        # Error-burst bonus: two or more error lines in one window is
        # operationally significant even when the ML signals are quiet
        # (the rest of the window can look perfectly normal).
        if x[0] >= 2:
            score = min(100, score + 10)
        reason = (
            f"{FEATURE_NAMES[i]}: {x[i]:.1f} vs baseline median {self.median[i]:.1f}"
        )
        if repetition_score and repetition_score >= score:
            score = max(score, repetition_score)
            reason = (
                f"Repeated transition: {repeated} occurrences vs "
                f"baseline limit {self.sequence_limit}"
            )
        return dict(
            stat=int(stat),
            forest=int(forest),
            sequence=int(seq),
            score=int(score),
            threshold=getattr(self, "alert_threshold", 65),
            reason=f"{reason} · sequence surprise percentile {seq_pct}",
            template=Counter(names).most_common(1)[0][0],
        )
