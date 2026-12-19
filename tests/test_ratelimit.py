from fastapi.testclient import TestClient

from api import ratelimit
from api.main import app


def test_limit_returns_429_with_retry_after(monkeypatch):
    monkeypatch.setenv("KH_RATE_LIMIT", "on")
    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "RULES", [("/roles", 2, 60), ("/", 300, 60)])
    c = TestClient(app)
    assert c.get("/roles").status_code == 200
    assert c.get("/roles").status_code == 200
    r = c.get("/roles")
    assert r.status_code == 429
    assert "rate limit" in r.json()["detail"]
    assert int(r.headers["Retry-After"]) >= 1
    assert c.get("/health").status_code == 200      # health is never limited
    ratelimit.reset()


def test_window_slides_and_keys_are_separate():
    ratelimit.reset()
    assert all(ratelimit.check("a", "/scenario/run", now=0) is None for _ in range(3))
    assert ratelimit.check("a", "/scenario/run", now=1) is not None
    assert ratelimit.check("b", "/scenario/run", now=1) is None     # other client
    assert ratelimit.check("a", "/scenario/run", now=601) is None   # window passed
    ratelimit.reset()


def test_off_switch(monkeypatch):
    monkeypatch.setenv("KH_RATE_LIMIT", "off")
    assert not ratelimit.enabled()
