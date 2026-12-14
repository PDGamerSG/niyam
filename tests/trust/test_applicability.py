"""Applicability register on an embedded Kuzu graph: functions and routes."""

from __future__ import annotations

import csv
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient
from trust_fixtures import CORPUS, FakeLLM, make_graph

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.temporal import RuleHistory
from niyam.trust import applicability, obligations
from niyam.trust.service import TrustService, get_trust

PASSAGES = {p.pid: p for p in CORPUS}


@pytest.fixture
def store(tmp_path):
    graph = make_graph(tmp_path)
    history = RuleHistory.local(passages=CORPUS)
    try:
        yield graph, history
    finally:
        history.close()
        graph.close()


def test_assess_supersede_and_history(store):
    graph, history = store
    first = applicability.assess(
        graph, "p-time", "applies", "Asha Rao", "We serve payment users", rule_history=history
    )
    assert first.status == "active" and first.verdict == "applies"
    assert first.reviewer == "Asha Rao" and first.stale is False
    assert first.document == "COBS" and first.document_id == 3
    assert first.passage_id == "19.17.1"

    second = applicability.assess(
        graph, "p-time", "partly", "Ben", "Only the retail book", rule_history=history
    )
    assert second.supersedes == first.id

    found = applicability.history(graph, "p-time", history)
    assert [a.id for a in found.history] == [first.id, second.id]
    old, new = found.history
    assert old.status == "completed" and old.superseded_by == second.id
    assert new.status == "active" and new.superseded_by is None
    assert found.current is not None and found.current.id == second.id
    assert applicability.history(graph, "p-tgt", history).current is None


def test_assess_checks_input(store):
    graph, _ = store
    with pytest.raises(ValueError):
        applicability.assess(graph, "p-time", "maybe", "A", "why")
    with pytest.raises(ValueError):
        applicability.assess(graph, "p-time", "applies", " ", "why")
    with pytest.raises(ValueError):
        applicability.assess(graph, "p-time", "applies", "A", "")
    with pytest.raises(applicability.UnknownPassage):
        applicability.assess(graph, "nope", "applies", "A", "why")
    with pytest.raises(ValueError):
        applicability.assess(graph, "p-time", "applies", "A", "why", obligation_id="obligation:x")


def test_assessment_of_one_obligation(store):
    graph, history = store
    found = obligations.extract_and_store(graph, PASSAGES["p-src"], FakeLLM(), "fake")
    ob = found.obligations[0]
    made = applicability.assess(
        graph, "p-src", "applies", "Asha", "We refund", obligation_id=ob.id, rule_history=history
    )
    assert made.obligation_id == ob.id and made.pid == "p-src"
    # An obligation of another passage is refused.
    with pytest.raises(ValueError):
        applicability.assess(graph, "p-time", "applies", "Asha", "x", obligation_id=ob.id)


def test_withdraw_keeps_the_record(store):
    graph, history = store
    made = applicability.assess(graph, "p-time", "applies", "Asha", "In scope")
    withdrawn = applicability.withdraw(graph, "p-time", "Ben", "Business line closed")
    assert withdrawn.id == made.id and withdrawn.status == "reversed"
    assert withdrawn.withdrawn_by == "Ben" and withdrawn.withdrawn_reason == "Business line closed"
    assert withdrawn.rationale == "In scope"
    found = applicability.history(graph, "p-time", history)
    assert found.current is None and [a.status for a in found.history] == ["reversed"]
    assert applicability.register(graph).items == []
    with pytest.raises(applicability.NoActiveAssessment):
        applicability.withdraw(graph, "p-time", "Ben", "again")
    # A new assessment after a withdrawal does not supersede the withdrawn one.
    again = applicability.assess(graph, "p-time", "does_not_apply", "Ben", "Out of scope now")
    assert again.supersedes is None
    assert applicability.history(graph, "p-time").history[0].status == "reversed"


def test_register_filters_and_counts(store):
    graph, history = store
    applicability.assess(graph, "p-time", "applies", "Asha Rao", "a")
    applicability.assess(graph, "p-tgt", "partly", "Ben Lee", "b")
    applicability.assess(graph, "p-other", "does_not_apply", "Asha Rao", "c")
    applicability.assess(graph, "p-other", "applies", "Asha Rao", "d")  # supersedes "c"

    full = applicability.register(graph, rule_history=history, passages=PASSAGES)
    assert [a.pid for a in full.items] == ["p-time", "p-tgt", "p-other"]
    assert full.counts.model_dump() == {"applies": 2, "does_not_apply": 0, "partly": 1, "stale": 0}

    assert [a.pid for a in applicability.register(graph, verdict="partly").items] == ["p-tgt"]
    by_asha = applicability.register(graph, reviewer="asha")
    assert {a.pid for a in by_asha.items} == {"p-time", "p-other"}
    assert [a.pid for a in applicability.register(graph, document=7).items] == ["p-other"]
    assert [a.pid for a in applicability.register(graph, document="gen").items] == ["p-other"]
    assert len(applicability.register(graph, document="COBS").items) == 2
    with pytest.raises(ValueError):
        applicability.register(graph, document="NOPE")
    with pytest.raises(ValueError):
        applicability.register(graph, verdict="maybe")


def test_stale_after_an_amendment(store):
    graph, history = store
    applicability.assess(graph, "p-time", "applies", "Asha", "13 month window applies")
    applicability.assess(graph, "p-tgt", "applies", "Asha", "Redress applies")
    history.amend("p-time", "Notify within 18 months.", date(2025, 4, 1), "Circular 7/2025")

    reg = applicability.register(graph, rule_history=history)
    stale = {a.pid: a.stale for a in reg.items}
    assert stale == {"p-time": True, "p-tgt": False}
    assert reg.counts.stale == 1
    item = next(a for a in reg.items if a.pid == "p-time")
    assert "version 2" in item.stale_reason and "Circular 7/2025" in item.stale_reason
    # A fresh assessment made after the amendment is not stale.
    fresh = applicability.assess(
        graph, "p-time", "applies", "Asha", "18 months", rule_history=history
    )
    assert fresh.stale is False
    # Without a rule history the amendment is not seen.
    assert applicability.register(graph).counts.stale == 0


def test_export_formats(store):
    graph, _ = store
    applicability.assess(graph, "p-time", "applies", "Asha", 'Says "notify", | pipes')
    reg = applicability.register(graph, passages=PASSAGES)
    rows = list(csv.reader(io.StringIO(applicability.to_csv(reg.items))))
    assert rows[0][:4] == ["document", "passage_id", "pid", "verdict"]
    assert rows[1][:4] == ["COBS", "19.17.1", "p-time", "applies"]
    assert rows[1][7] == 'Says "notify", | pipes'
    md = applicability.to_markdown(reg)
    assert md.startswith("# Applicability register") and "\\| pipes" in md


# Routes


@pytest.fixture
def client(tmp_path):
    graph = make_graph(tmp_path)
    history = RuleHistory.local(passages=CORPUS)
    trust = TrustService(Settings(), graph=graph, llm=FakeLLM())
    services = Services(Settings(), passages=CORPUS, history=history)
    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_trust] = lambda: trust
    try:
        yield TestClient(app), history
    finally:
        app.dependency_overrides.clear()
        history.close()
        graph.close()


def test_routes_flow(client):
    http, history = client
    made = http.post(
        "/passages/p-time/applicability",
        json={"verdict": "applies", "reviewer": "Asha Rao", "rationale": "In scope"},
    )
    assert made.status_code == 200, made.text
    body = made.json()
    for key in ("id", "pid", "verdict", "reviewer", "rationale", "obligation_id", "status",
                "stale", "made_at", "superseded_by"):  # fmt: skip
        assert key in body
    assert body["status"] == "active" and body["stale"] is False

    http.post(
        "/passages/p-time/applicability",
        json={"verdict": "partly", "reviewer": "Ben", "rationale": "Retail only"},
    )
    found = http.get("/passages/p-time/applicability").json()
    assert found["current"]["verdict"] == "partly"
    assert [a["status"] for a in found["history"]] == ["completed", "active"]
    assert found["history"][0]["superseded_by"] == found["current"]["id"]
    assert found["amendments_checked"] is True

    history.amend("p-time", "Notify within 18 months.", date(2025, 4, 1), "Circular 7/2025")
    reg = http.get("/applicability").json()
    assert reg["counts"] == {"applies": 0, "does_not_apply": 0, "partly": 1, "stale": 1}
    item = reg["items"][0]
    assert item["document"] == "COBS" and item["passage_id"] == "19.17.1" and item["stale"] is True
    assert http.get("/applicability", params={"verdict": "applies"}).json()["items"] == []
    assert http.get("/applicability", params={"verdict": "maybe"}).status_code == 422
    assert len(http.get("/applicability", params={"document": "COBS"}).json()["items"]) == 1
    assert len(http.get("/applicability", params={"document": "3"}).json()["items"]) == 1
    assert http.get("/applicability", params={"document": "GEN"}).json()["items"] == []
    assert http.get("/applicability", params={"document": "NOPE"}).status_code == 422

    withdrawn = http.post(
        "/passages/p-time/applicability/withdraw", json={"reviewer": "Ben", "reason": "Closed"}
    )
    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "reversed"
    again = http.post(
        "/passages/p-time/applicability/withdraw", json={"reviewer": "Ben", "reason": "Closed"}
    )
    assert again.status_code == 404


def test_route_errors(client):
    http, _ = client
    bad = {"verdict": "maybe", "reviewer": "A", "rationale": "x"}
    assert http.post("/passages/p-time/applicability", json=bad).status_code == 422
    good = {"verdict": "applies", "reviewer": "A", "rationale": "x"}
    assert http.post("/passages/nope/applicability", json=good).status_code == 404
    assert http.get("/passages/nope/applicability").status_code == 404
    wrong_ob = {**good, "obligation_id": "obligation:none"}
    assert http.post("/passages/p-time/applicability", json=wrong_ob).status_code == 422


def test_writes_need_the_api_key(client, monkeypatch):
    http, _ = client
    monkeypatch.setenv("NIYAM_API_KEY", "secret-key")
    body = {"verdict": "applies", "reviewer": "A", "rationale": "x"}
    assert http.post("/passages/p-time/applicability", json=body).status_code == 401
    withdraw = {"reviewer": "A", "reason": "x"}
    assert http.post("/passages/p-time/applicability/withdraw", json=withdraw).status_code == 401
    keyed = http.post(
        "/passages/p-time/applicability", json=body, headers={"X-API-Key": "secret-key"}
    )
    assert keyed.status_code == 200
    # Reads stay open.
    assert http.get("/applicability").status_code == 200
    assert http.get("/passages/p-time/applicability").status_code == 200


def test_csv_and_markdown_export(client):
    http, _ = client
    http.post(
        "/passages/p-other/applicability",
        json={"verdict": "does_not_apply", "reviewer": "Asha", "rationale": "No capital rules"},
    )
    exported = http.get("/applicability/export", params={"format": "csv"})
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    assert "attachment" in exported.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(exported.text)))
    assert rows[1][:4] == ["GEN", "2.1", "p-other", "does_not_apply"]
    md = http.get("/applicability/export", params={"format": "markdown"})
    assert md.headers["content-type"].startswith("text/markdown")
    assert "Does not apply: 1" in md.text
    assert http.get("/applicability/export", params={"format": "pdf"}).status_code == 422
