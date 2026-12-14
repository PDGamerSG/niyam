from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from niyam.api.security import AccessControl, AskLimiter, describe


def build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(AccessControl)

    @app.post("/amendments")
    def amend():
        return {"written": True}

    @app.post("/ask")
    def ask():
        return {"answer": "ok"}

    @app.post("/answers/check")
    def check():
        return {"ok": True}

    @app.get("/passages/x")
    def read():
        return {"pid": "x"}

    return app


def test_write_routes_are_open_without_a_configured_key(monkeypatch):
    monkeypatch.delenv("NIYAM_API_KEY", raising=False)
    client = TestClient(build_app())
    assert client.post("/amendments").status_code == 200
    assert describe()["write_routes_protected"] is False


def test_write_routes_need_the_key_when_one_is_configured(monkeypatch):
    monkeypatch.setenv("NIYAM_API_KEY", "s3cret-key")
    client = TestClient(build_app())
    assert client.post("/amendments").status_code == 401
    assert client.post("/amendments", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/amendments", headers={"X-API-Key": "s3cret-key"}).status_code == 200
    bearer = {"Authorization": "Bearer s3cret-key"}
    assert client.post("/amendments", headers=bearer).status_code == 200
    assert describe()["write_routes_protected"] is True


def test_reads_and_checks_stay_open_with_a_key_configured(monkeypatch):
    monkeypatch.setenv("NIYAM_API_KEY", "s3cret-key")
    client = TestClient(build_app())
    assert client.get("/passages/x").status_code == 200
    assert client.post("/answers/check").status_code == 200
    assert client.post("/ask").status_code == 200


def test_ask_is_rate_limited_per_client(monkeypatch):
    monkeypatch.setenv("NIYAM_ASK_PER_MINUTE", "2")
    client = TestClient(build_app())
    assert [client.post("/ask").status_code for _ in range(3)] == [200, 200, 429]


def test_ask_window_slides_and_clients_are_separate(monkeypatch):
    monkeypatch.setenv("NIYAM_ASK_PER_MINUTE", "1")
    limiter = AskLimiter()
    assert limiter.check("a", now=1_000.0) is None
    assert "rate limit" in limiter.check("a", now=1_010.0)
    assert limiter.check("b", now=1_010.0) is None
    assert limiter.check("a", now=1_061.0) is None


def test_ask_daily_cap_resets_at_the_utc_day(monkeypatch):
    monkeypatch.setenv("NIYAM_ASK_PER_MINUTE", "0")
    monkeypatch.setenv("NIYAM_ASK_DAILY_LIMIT", "2")
    limiter = AskLimiter()
    day = 86_400.0 * 20_000
    assert limiter.check("a", now=day + 10) is None
    assert limiter.check("b", now=day + 20) is None
    assert "daily limit" in limiter.check("c", now=day + 30)
    assert limiter.check("c", now=day + 86_400 + 5) is None


@pytest.mark.parametrize("value", ["", "abc", "-4"])
def test_bad_limit_values_fall_back(monkeypatch, value):
    monkeypatch.setenv("NIYAM_ASK_PER_MINUTE", value)
    assert describe()["ask_per_minute"] >= 0
