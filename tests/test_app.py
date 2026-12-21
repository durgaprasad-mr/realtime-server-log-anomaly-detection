import app as app_module


def client():
    return app_module.app.test_client()


def test_health():
    r = client().get("/health")
    assert r.status_code == 200
    assert r.json["status"] == "ok"


def test_ingest_validation():
    c = client()
    assert c.post("/ingest", json={"service": "api", "lines": ["x"] * 10}).status_code == 400
    assert c.post("/ingest", json={"service": "gateway", "lines": ["x"] * 9}).status_code == 400
    r = c.post(
        "/ingest",
        json={"service": "database", "lines": ["ERROR database connection timeout duration=850ms"] * 10},
    )
    assert r.status_code == 200
    assert r.json["score"] >= 65


def test_review_missing_window_is_404():
    r = client().post("/review/999999999/Confirmed", json={})
    assert r.status_code == 404


def test_health_reports_calibrated_threshold_and_json_errors():
    c = client()
    health = c.get("/health").json
    assert 55 <= health["alert_threshold"] <= 70
    bad = c.post("/ingest", json={"service": "gateway", "lines": ["x"] * 9})
    assert bad.status_code == 400
    assert "10" in bad.json["error"]
