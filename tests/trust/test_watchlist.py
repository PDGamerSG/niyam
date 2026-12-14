"""Watchlist on an embedded Kuzu graph, with an in-memory citation graph."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from trust_fixtures import CORPUS, FakeLLM, make_graph

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.graph.backend import MemoryBackend
from niyam.temporal import RuleHistory
from niyam.trust import applicability, watchlist
from niyam.trust.service import TrustService, get_trust
from niyam.types import PathStep

PASSAGES = {p.pid: p for p in CORPUS}
# p-src cites p-tgt and p-time; p-tgt cites p-time.
EDGES = [
    PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-tgt"),
    PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-time"),
    PathStep(from_pid="p-tgt", relation="REFERS_TO", to_pid="p-time"),
]


@pytest.fixture
def store(tmp_path):
    graph = make_graph(tmp_path)
    history = RuleHistory.local(passages=CORPUS)
    try:
        yield graph, history
    finally:
        history.close()
        graph.close()


def test_watch_unwatch_keeps_versions(store):
    graph, _ = store
    first = watchlist.watch(graph, "p-time", "Asha Rao")
    assert first.watching and first.reviewer == "Asha Rao"
    again = watchlist.watch(graph, "p-time", "Asha Rao")
    assert again.preference_id == first.preference_id and again.watched_at == first.watched_at
    watchlist.watch(graph, "p-other", "Ben")
    assert [w.pid for w in watchlist.watches(graph, "Asha Rao")] == ["p-time"]
    assert {w.pid for w in watchlist.watches(graph)} == {"p-time", "p-other"}

    removed = watchlist.unwatch(graph, "p-time", "Asha Rao")
    assert removed.watching is False and removed.removed_at is not None
    assert watchlist.watches(graph, "Asha Rao") == []
    versions = graph.preferences.versions(first.preference_id)
    assert [v.properties["watching"] for v in versions] == [False, True]
    with pytest.raises(watchlist.NotWatched):
        watchlist.unwatch(graph, "p-time", "Asha Rao")
    back = watchlist.watch(graph, "p-time", "Asha Rao")
    assert back.watching and back.removed_at is None
    with pytest.raises(applicability.UnknownPassage):
        watchlist.watch(graph, "nope", "Asha Rao")


def test_changes_in_rule_and_dependents(store):
    graph, history = store
    watchlist.watch(graph, "p-time", "Asha")
    watchlist.watch(graph, "p-tgt", "Asha")
    time.sleep(0.01)
    history.amend("p-src", "Refund within one day.", date(2025, 4, 1), "Circular 8/2025")
    report = watchlist.watchlist(
        graph, "Asha", rule_history=history, backend=MemoryBackend(EDGES), passages=PASSAGES
    )
    by_pid = {item.pid: item for item in report.items}
    time_rule = by_pid["p-time"]
    assert time_rule.changes == [] and time_rule.dependents == 2
    (dep,) = time_rule.changed_dependents
    assert dep.pid == "p-src" and dep.hops == 1 and dep.document == "COBS"
    assert dep.changes[0].source == "Circular 8/2025"
    assert by_pid["p-tgt"].dependents == 1

    one_hop = watchlist.watchlist(graph, "Asha", hops=1, backend=MemoryBackend(EDGES))
    assert one_hop.changes_checked is False
    assert all(item.changed_dependents == [] for item in one_hop.items)

    # A change recorded before `since` is not listed.
    later = watchlist.watchlist(
        graph, "Asha", since=datetime.now(UTC), rule_history=history, backend=MemoryBackend(EDGES)
    )
    assert all(not item.changed_dependents for item in later.items)


def test_amendment_to_the_rule_itself(store):
    graph, history = store
    watchlist.watch(graph, "p-time", "Asha")
    history.amend("p-time", "Notify within 18 months.", date(2025, 4, 1), "Circular 7/2025")
    report = watchlist.watchlist(graph, rule_history=history)
    (item,) = report.items
    assert [c.version for c in item.changes] == [2]
    assert report.dependents_checked is False


@pytest.fixture
def client(tmp_path):
    graph = make_graph(tmp_path)
    history = RuleHistory.local(passages=CORPUS)
    trust = TrustService(Settings(), graph=graph, llm=FakeLLM())
    services = Services(Settings(), passages=CORPUS, history=history, backend=MemoryBackend(EDGES))
    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_trust] = lambda: trust
    try:
        yield TestClient(app), history
    finally:
        app.dependency_overrides.clear()
        history.close()
        graph.close()


def test_watchlist_routes(client, monkeypatch):
    http, history = client
    made = http.post("/watchlist/p-time", json={"reviewer": "Asha"})
    assert made.status_code == 200 and made.json()["watching"] is True
    assert http.post("/watchlist/nope", json={"reviewer": "Asha"}).status_code == 404
    history.amend("p-tgt", "Redress applies always.", date(2025, 4, 1), "Circular 9/2025")

    listed = http.get("/watchlist", params={"reviewer": "Asha"}).json()
    assert listed["dependents_checked"] and listed["changes_checked"]
    (item,) = listed["items"]
    assert item["pid"] == "p-time" and item["dependents"] == 2
    assert [d["pid"] for d in item["changed_dependents"]] == ["p-tgt"]
    old = http.get("/watchlist", params={"since": "2020-01-01", "by": "effective"}).json()
    assert old["items"][0]["changed_dependents"][0]["changes"][0]["version"] == 2
    assert http.get("/watchlist", params={"hops": 3}).status_code == 422

    monkeypatch.setenv("NIYAM_API_KEY", "secret-key")
    assert http.post("/watchlist/p-time", json={"reviewer": "Asha"}).status_code == 401
    assert http.delete("/watchlist/p-time", params={"reviewer": "Asha"}).status_code == 401
    removed = http.delete(
        "/watchlist/p-time", params={"reviewer": "Asha"}, headers={"X-API-Key": "secret-key"}
    )
    assert removed.status_code == 200 and removed.json()["watching"] is False
    assert http.get("/watchlist").json()["items"] == []
    gone = http.delete(
        "/watchlist/p-time", params={"reviewer": "Asha"}, headers={"X-API-Key": "secret-key"}
    )
    assert gone.status_code == 404
