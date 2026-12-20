import random

from detector import Detector, redact, sample, valid_window


def test_valid_window():
    assert valid_window(["INFO ok"] * 10)
    assert not valid_window(["INFO ok"] * 9)
    assert not valid_window([""] * 10)
    assert not valid_window("INFO ok")


def test_redact_hides_secrets():
    line = redact("ERROR token=abc123 user=bob@example.com ip 10.0.0.1")
    assert "abc123" not in line
    assert "bob@example.com" not in line
    assert "10.0.0.1" not in line


def test_anomalous_window_scores_higher_than_normal():
    detector = Detector()
    rng = random.Random(7)
    normal = detector.score(sample(rng, "normal"))["score"]
    timeout = detector.score(sample(rng, "timeout"))["score"]
    sequence = detector.score(sample(rng, "sequence"))["score"]
    assert timeout >= 65
    assert sequence >= 65
    assert timeout > normal
