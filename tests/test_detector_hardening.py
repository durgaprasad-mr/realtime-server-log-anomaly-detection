import random

import pytest

from detector import Detector, redact, sample
from evaluate import hard_cases


@pytest.fixture(scope="module")
def detector():
    return Detector()


def test_redact_hides_common_secret_shapes():
    line = redact(
        "ERROR Authorization: Bearer abc.def-123 "
        "jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.signaturepart "
        "aws=AKIAIOSFODNN7EXAMPLE url=https://user:pass@example.com/path"
    )
    for secret in ("abc.def-123", "eyJhbGciOiJIUzI1NiJ9", "AKIAIOSFODNN7EXAMPLE", "user:pass"):
        assert secret not in line


def test_detector_validates_input(detector):
    with pytest.raises(ValueError):
        detector.score([])
    with pytest.raises(ValueError):
        detector.score(["ok"] * 101)
    with pytest.raises(ValueError):
        detector.score([123] * 10)
    with pytest.raises(ValueError):
        Detector(training=[sample(random.Random(1))])


def test_single_error_does_not_page_but_burst_does(detector):
    rng = random.Random(3)
    normal = sample(rng, "normal")
    one_error = normal[:9] + ["ERROR HTTP 500 upstream unavailable duration=40ms"]
    three_errors = normal[:7] + ["ERROR HTTP 500 upstream unavailable duration=40ms"] * 3
    assert detector.score(one_error)["score"] < detector.alert_threshold
    assert detector.score(three_errors)["score"] >= detector.alert_threshold


def test_deploy_window_stays_below_threshold(detector):
    rng = random.Random(11)
    scores = [detector.score(sample(rng, "deploy"))["score"] for _ in range(20)]
    assert sum(s >= detector.alert_threshold for s in scores) <= 2


def test_calibrated_threshold_is_sane(detector):
    assert 55 <= detector.alert_threshold <= 70
    result = detector.score(sample(random.Random(5), "timeout"))
    assert result["threshold"] == detector.alert_threshold
    assert result["score"] >= detector.alert_threshold


def test_hard_cases_are_balanced_and_labelled():
    rows = hard_cases(random.Random(99), per_class=50)
    assert len(rows) == 100
    assert sum(r["label"] for r in rows) == 50
    assert all(len(r["lines"]) == 10 for r in rows)
