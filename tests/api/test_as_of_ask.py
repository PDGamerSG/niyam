"""Dated answers with a recording answerer and temporary SelfGraph history."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from conftest import PASSAGES
from fastapi.testclient import TestClient

from niyam.answer.prompt import build_answer_prompt
from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.demo.seed import load
from niyam.graph.backend import MemoryBackend
from niyam.graph.citations import Edge
from niyam.temporal import RuleHistory
from niyam.types import Answer, Passage, Retrieval, RetrievedPassage

SOURCE, TARGET, NOTICE, OTHER = [Passage(**row) for row in PASSAGES]
QUESTION = "How long does the user have to notify the provider?"
NEW_TEXT = NOTICE.text.replace("13 months", "18 months")
DAY = "2026-04-01"


class FixedRetriever:
    name = "graph"

    def __init__(self, passages, edge):
        self.hits = []
        self.meta = {}
        for i, passage in enumerate(passages, 1):
            path = [edge] if edge and passage.pid == edge.to_pid else []
            self.hits.append(
                RetrievedPassage(
                    passage=passage,
                    score=1 / i,
                    rank=i,
                    origin="REFERS_TO" if path else "seed",
                    path=path,
                )
            )

    def retrieve(self, question, k=10):
        return Retrieval(
            question=question, retriever=self.name, passages=self.hits[:k], meta=self.meta
        )


class RecordingAnswerer:
    """Record the real prompt and quote the first passage in the answer."""

    def answer(self, question, retrieval):
        self.retrieval = retrieval
        self.prompt = build_answer_prompt(question, retrieval, show_paths=True)
        if not retrieval.passages:
            return Answer(text="INSUFFICIENT: No passages.", abstained=True)
        text = retrieval.passages[0].passage.text.rstrip(".")
        return Answer(text=f"{text} [P1].", cited_pids=retrieval.pids)


@pytest.fixture
def make(monkeypatch):
    def build(history=None, passages=(NOTICE, OTHER), edge=None):
        answerer = RecordingAnswerer()
        retriever = FixedRetriever(passages, edge)
        services = Services(
            passages=list(passages),
            retrievers={"graph": retriever, "graph_adaptive": retriever},
            backend=MemoryBackend([edge] if edge else []),
            answerer=answerer,
            history=history,
        )
        monkeypatch.setitem(app.dependency_overrides, get_services, lambda: services)
        return TestClient(app), answerer, services

    return build


def ask(client, **extra):
    body = {"question": QUESTION, "language": "en", "retriever": "graph", **extra}
    response = client.post("/ask", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def history():
    with RuleHistory.local(passages=[SOURCE, TARGET, NOTICE, OTHER]) as store:
        yield store


def test_no_date_keeps_order_and_prompt_bytes_without_opening_history(make, monkeypatch):
    edge = Edge(
        from_pid=SOURCE.pid, to_pid=NOTICE.pid, relation="REFERS_TO", evidence="Rules 19.17.1"
    )
    client, answerer, services = make(passages=(SOURCE, NOTICE, OTHER), edge=edge)
    unopened = Mock(side_effect=AssertionError("unexpected history read"))
    monkeypatch.setattr(services, "history", unopened)
    original = services.retriever("graph").retrieve(QUESTION)
    expected = build_answer_prompt(QUESTION, original, show_paths=True)
    for fields in ({}, {"as_of": None, "known_at": None}, {"known_at": "2026-01-01T00:00:00Z"}):
        body = ask(client, **fields)
        assert body["as_of_check"] is None
        assert not body["degraded"]
        assert [item["pid"] for item in body["cited"]] == original.pids == answerer.retrieval.pids
        assert answerer.prompt.system.encode() == expected.system.encode()
        assert answerer.prompt.user.encode() == expected.user.encode()
    unopened.assert_not_called()


def test_dated_evidence_drives_prompt_quotes_and_figure_check(make, history):
    history.amend(NOTICE.pid, NEW_TEXT, DAY, "Test circular")
    client, answerer, _ = make(history)
    for day, number, text in [("2026-03-31", 1, NOTICE.text), (DAY, 2, NEW_TEXT)]:
        body = ask(client, as_of=day)
        check = body["as_of_check"]
        assert not body["degraded"]
        assert check["as_of"] == day and check["known_at"] is None
        assert "current corpus" in check["note"]
        assert check["unchanged"] == 1 and check["dropped"] == []
        version = client.get(f"/passages/{NOTICE.pid}/as-of?date={day}").json()
        assert check["versions_used"] == [
            {
                "pid": NOTICE.pid,
                "label": "COBS 19.17.1",
                "version": number,
                "effective_from": version["effective_from"],
                "effective_to": version["effective_until"],
                "source": version["source"],
            }
        ]
        assert text == version["text"] == body["cited"][0]["quote"]
        assert text in answerer.prompt.user
        assert body["answer_english"] == text.rstrip(".") + " [P1]."
        assert body["citation_check"]["ok"], body["citation_check"]
        assert body["cited"][1]["quote"] == OTHER.text
        assert answerer.retrieval.pids == [NOTICE.pid, OTHER.pid]
    # A shared retriever must still hold the original passage after a dated answer.
    assert ask(client)["cited"][0]["quote"] == NOTICE.text


def test_known_at_excludes_later_amendment_and_its_retirement_date(make, history):
    history.register(NOTICE)
    known = datetime.now(UTC)
    history.amend(NOTICE.pid, NEW_TEXT, DAY, "Test circular")
    client, answerer, _ = make(history)
    body = ask(client, as_of=DAY, known_at=known.isoformat())
    check = body["as_of_check"]
    assert datetime.fromisoformat(check["known_at"]) == known
    (version,) = check["versions_used"]
    assert version["version"] == 1 and version["effective_to"] is None
    assert NOTICE.text in answerer.prompt.user and NEW_TEXT not in answerer.prompt.user
    assert body["cited"][0]["quote"] == NOTICE.text
    assert "18 months" in ask(client, as_of=DAY)["answer"]


def test_before_first_record_uses_corpus_as_in_replay(make, history):
    history.amend(NOTICE.pid, NEW_TEXT, DAY, "Test circular")
    client, _, _ = make(history)
    body = ask(client, as_of=DAY, known_at="2020-01-01T00:00:00Z")
    assert body["as_of_check"]["unchanged"] == 2
    assert body["as_of_check"]["versions_used"] == []
    assert body["cited"][0]["quote"] == NOTICE.text


def test_not_yet_in_force_drops_passage_and_renumbers_evidence(make, history):
    history.register(SOURCE, effective_date="2026-05-01")
    edge = Edge(from_pid=SOURCE.pid, to_pid=NOTICE.pid, relation="REFERS_TO", evidence=SOURCE.text)
    client, answerer, _ = make(history, (SOURCE, NOTICE), edge)
    body = ask(client, as_of=DAY)
    assert body["as_of_check"]["dropped"] == [SOURCE.pid]
    assert "no text in force" in body["as_of_check"]["note"]
    assert SOURCE.text not in answerer.prompt.user
    assert answerer.retrieval.pids == [NOTICE.pid]
    assert answerer.retrieval.passages[0].rank == 1
    assert body["cited"][0]["tag"] == 1
    assert body["paths"] == []
    assert body["citation_check"]["ok"]
    empty = ask(client, as_of=DAY, k=1)
    assert empty["cited"] == [] and answerer.retrieval.pids == []
    assert empty["as_of_check"]["dropped"] == [SOURCE.pid]


def test_current_graph_cannot_reintroduce_a_superseded_quote(make, history):
    edge = Edge(
        from_pid=SOURCE.pid,
        to_pid=NOTICE.pid,
        relation="REFERS_TO",
        citation="Rules 19.17.1",
        evidence=SOURCE.text,
    )
    history.amend(SOURCE.pid, "The provider must refund the amount.", DAY, "Test circular")
    client, answerer, services = make(history, (SOURCE, NOTICE), edge)
    services.retriever("graph_adaptive").meta["walk"] = [
        {
            "pid": NOTICE.pid,
            "via": SOURCE.pid,
            "direction": "cited by the seed",
            "citation": edge.citation,
            "admitted": True,
            "reason": "test",
            "chance": 1.0,
        }
    ]
    options = {"retriever": "graph_adaptive", "check_exceptions": True}
    before = ask(client, as_of="2026-03-31", **options)
    assert before["connections"] and before["paths"] and before["exception_check"]["quote"]
    assert edge.citation in answerer.prompt.user
    after = ask(client, as_of=DAY, **options)
    assert edge.citation not in answerer.prompt.user
    assert after["paths"] == after["connections"] == after["cited"][1]["path"] == []
    assert after["walk"][0]["citation"] == after["exception_check"]["quote"] == ""


@pytest.mark.parametrize("fail_on_open", [True, False])
def test_history_failure_uses_all_current_text_and_reports_it(
    make, history, monkeypatch, fail_on_open
):
    history.amend(NOTICE.pid, NEW_TEXT, DAY, "Test circular")
    client, answerer, services = make(history)
    if fail_on_open:
        monkeypatch.setattr(services, "history", Mock(side_effect=ConnectionError()))
    else:
        history.register(OTHER)
        first = history.version_as_of(NOTICE.pid, DAY)
        monkeypatch.setattr(history, "version_as_of", Mock(side_effect=[first, OSError()]))
    body = ask(client, as_of=DAY)
    check = body["as_of_check"]
    assert body["degraded"]
    assert "history unavailable" in check["note"]
    assert any("current corpus text" in note for note in body["degraded_reasons"])
    assert check["unchanged"] == 2 and check["versions_used"] == check["dropped"] == []
    assert NOTICE.text in answerer.prompt.user and NEW_TEXT not in answerer.prompt.user
    assert body["cited"][0]["quote"] == NOTICE.text


def test_demo_cobs_refund_before_and_after_simulated_amendment(make):
    seed = load()
    amendment = next(a for a in seed["amendments"] if a["rule"] == "COBS 19.19.1.(2)")
    pid = amendment["pid"]
    original = next(o for o in seed["obligations"] if o["pid"] == pid)["items"][0]["quote"]
    passage = Passage(pid=pid, document_id=3, passage_id="19.19.1.(2)", text=original)
    with RuleHistory.local(passages=[passage]) as history:
        history.amend(pid, amendment["text"], amendment["effective_date"], amendment["source"])
        client, answerer, _ = make(history, [passage])
        question = "When must the Payment Service Provider refund an unauthorised transaction?"
        before = ask(client, question=question, as_of="2026-03-01")
        assert original in answerer.prompt.user
        assert before["cited"][0]["quote"] == original
        assert "day following the day" in before["answer"]
        after = ask(client, question=question, as_of="2026-04-01")
        assert amendment["text"] in answerer.prompt.user
        assert after["cited"][0]["quote"] == amendment["text"]
        assert "Business Day on which" in after["answer"]
        (used,) = after["as_of_check"]["versions_used"]
        assert used["label"] == amendment["rule"]
        assert used["version"] == 2 and used["source"] == amendment["source"]
