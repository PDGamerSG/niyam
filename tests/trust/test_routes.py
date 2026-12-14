"""Trust routes with FastAPI's TestClient, an embedded Kuzu graph and a fake LLM."""

from __future__ import annotations

import json
import time
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from trust_fixtures import CORPUS, make_graph

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.temporal import RuleHistory
from niyam.trust.review import citation_id
from niyam.trust.service import TrustService, get_trust
from niyam.types import Usage

REFUND_REPLY = {
    "obligations": [
        {
            "actor": "the Payment Service Provider",
            "modality": "must",
            "action": "refund the amount",
            "condition": "where an executed Payment Transaction was not authorised",
            "deadline": "",
            "quote": "the Payment Service Provider must refund the amount",
        }
    ]
}


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def complete(self, system, user, model, max_tokens=1024, effort=None, use_cache=True):
        self.calls += 1
        if "must refund" in user:
            return (json.dumps(REFUND_REPLY), Usage())
        return ('{"obligations": []}', Usage())


@pytest.fixture
def setup(tmp_path):
    results = tmp_path / "results"
    settings = Settings(NIYAM_RESULTS_DIR=results)
    graph = make_graph(tmp_path)
    history = RuleHistory.local(passages=CORPUS)
    llm = FakeLLM()
    trust = TrustService(settings, graph=graph, llm=llm)
    services = Services(settings, passages=CORPUS, history=history)
    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_trust] = lambda: trust
    try:
        yield TestClient(app), trust, history, llm, results
    finally:
        app.dependency_overrides.clear()
        history.close()
        graph.close()


def test_citation_evidence_and_review_flow(setup):
    client, trust, *_ = setup
    edge = client.get("/citations/p-src/p-tgt")
    assert edge.status_code == 200
    body = edge.json()
    assert body["status"] == "unreviewed"
    assert body["relation_id"] == citation_id("p-src", "p-tgt")
    assert body["evidence"][0]["quote"] == "Rules 19.17.1 and 19.17.2"

    approved = client.post(
        "/citations/p-src/p-tgt/review",
        json={"reviewer": "Asha Rao", "decision": "approve", "note": "Rule text checked"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["certified_by"] == "Asha Rao"
    assert approved.json()["reviews"][0]["note"] == "Rule text checked"

    rejected = client.post(
        "/citations/p-src/p-tgt/review", json={"reviewer": "Ben", "decision": "reject"}
    )
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["certified_by"] is None


def test_citation_errors(setup):
    client, *_ = setup
    assert client.get("/citations/p-tgt/p-src").status_code == 404
    bad = client.post("/citations/p-src/p-tgt/review", json={"reviewer": "A", "decision": "ok"})
    assert bad.status_code == 422
    missing = client.post(
        "/citations/p-src/nope/review", json={"reviewer": "A", "decision": "approve"}
    )
    assert missing.status_code == 404


def test_review_queue(setup):
    client, trust, *_ = setup
    trust.graph().relations.update(
        citation_id("p-src", "p-time"), set_properties={"confidence": 0.7}
    )
    queue = client.get("/citations/review-queue", params={"limit": 5}).json()
    assert queue["pending"] == 1
    assert queue["items"][0]["from_pid"] == "p-src" and queue["items"][0]["confidence"] == 0.7
    client.post("/citations/p-src/p-time/review", json={"reviewer": "A", "decision": "approve"})
    assert client.get("/citations/review-queue").json() == {"pending": 0, "items": []}


def test_answer_check(setup):
    client, *_ = setup
    good = client.post(
        "/answers/check",
        json={
            "answer": "The user must notify the provider within 13 months [P1].",
            "cited": [{"pid": "p-time"}],
        },
    )
    assert good.status_code == 200 and good.json()["ok"] is True
    bad = client.post(
        "/answers/check",
        json={
            "answer": "The user must notify within 1.3 months [P2]. See [P4].",
            "cited": [{"pid": "p-time", "n": 2}],
        },
    ).json()
    assert bad["ok"] is False
    assert bad["unknown_citations"] == ["P4"]
    assert bad["unsupported_figures"][0]["figure"] == "1.3 months"
    unknown = client.post("/answers/check", json={"answer": "x", "cited": [{"pid": "nope"}]})
    assert unknown.status_code == 404


def test_obligations_extract_store_and_list(setup):
    client, _, _, llm, _ = setup
    created = client.post("/passages/p-src/obligations")
    assert created.status_code == 200
    body = created.json()
    assert body["stored"] is False
    (ob,) = body["obligations"]
    assert ob["actor"] == "Payment Service Provider" and ob["modality"] == "must"

    again = client.post("/passages/p-src/obligations").json()
    assert again["stored"] is True and again["obligations"][0]["id"] == ob["id"]
    assert llm.calls == 1

    stored = client.get("/passages/p-src/obligations").json()
    assert [o["id"] for o in stored["obligations"]] == [ob["id"]]
    assert client.get("/passages/p-tgt/obligations").json()["obligations"] == []

    register = client.get("/obligations", params={"actor": "provider", "modality": "must"})
    assert [o["pid"] for o in register.json()["obligations"]] == ["p-src"]
    assert client.get("/obligations", params={"document_id": 7}).json()["obligations"] == []
    assert client.get("/obligations", params={"modality": "sometimes"}).status_code == 422
    assert client.post("/passages/nope/obligations").status_code == 404


def test_obligations_without_llm_is_503(setup, monkeypatch):
    client, trust, *_ = setup
    trust._llm = None

    def no_backend():
        raise RuntimeError("no LLM backend")

    monkeypatch.setattr(trust, "llm", no_backend)
    response = client.post("/passages/p-src/obligations")
    assert response.status_code == 503
    assert response.json()["dependency"] == "LLM"


def test_replay_and_timeline(setup):
    client, _, history, *_ = setup
    time.sleep(0.01)
    before = datetime.now(UTC)
    time.sleep(0.01)
    history.amend("p-time", "Notify within 18 months.", date(2025, 4, 1), "Circular 7/2025")

    then = client.get(
        "/passages/p-time/replay",
        params={"effective": "2025-06-01", "known_at": before.isoformat()},
    ).json()
    assert then["basis"] == "corpus" and "13 months" in then["version"]["text"]
    assert then["changed_since"] is True and "18 months" in then["now"]["text"]

    now = client.get("/passages/p-time/replay", params={"effective": "2025-06-01"}).json()
    assert now["version"]["version"] == 2 and now["changed_since"] is False

    timeline = client.get("/passages/p-time/timeline").json()
    assert {"relation_added", "relation_retired"} <= {e["change"] for e in timeline}
    unknown = client.get("/passages/nope/replay", params={"effective": "2025-01-01"})
    assert unknown.status_code == 404
    assert client.get("/passages/p-time/replay").status_code == 422


def test_readiness_route(setup):
    client, _, _, _, results = setup
    assert client.get("/trust/readiness").status_code == 404
    from niyam.trust.readiness import save

    save(results, {"ready": True, "lint": {"unsupported_fact": 4}})
    assert client.get("/trust/readiness").json()["lint"] == {"unsupported_fact": 4}


def test_graph_failure_is_503(tmp_path):
    services = Services(Settings(), passages=CORPUS)

    class Down(TrustService):
        def graph(self):
            raise ConnectionError("HydraDB refused the connection")

    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_trust] = lambda: Down(Settings())
    try:
        response = TestClient(app).get("/citations/p-src/p-tgt")
        assert response.status_code == 503
        assert response.json()["dependency"] == "trust graph"
    finally:
        app.dependency_overrides.clear()
