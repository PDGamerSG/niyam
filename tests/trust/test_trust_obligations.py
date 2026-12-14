from __future__ import annotations

import json

import pytest
from trust_fixtures import CORPUS, make_graph

from niyam.trust import obligations
from niyam.types import Usage

REFUND = CORPUS[0]  # "... the Payment Service Provider must refund the amount."
NOTICE = CORPUS[2]  # "A Payment Service User must notify the provider within 13 months."


class FakeLLM:
    """Answers with prepared JSON and counts the calls."""

    def __init__(self, replies: dict[str, list[dict]]):
        self.replies = replies
        self.calls: list[tuple[str, str, str]] = []

    def complete(self, system, user, model, max_tokens=1024, effort=None, use_cache=True):
        self.calls.append((system, user, model))
        for marker, items in self.replies.items():
            if marker in user:
                return ("Here it is:\n" + json.dumps({"obligations": items}), Usage())
        return ('{"obligations": []}', Usage())


NOTICE_REPLY = [
    {
        "actor": "A Payment Service User",
        "modality": "must",
        "action": "notify the provider",
        "condition": "",
        "deadline": "within 13 months",
        "quote": "A Payment Service User must notify the provider within 13 months.",
    },
    {
        "actor": "Payment Service User",
        "modality": "must",
        "action": "notify the provider",
        "deadline": "within 18 months",
        "quote": "must notify the provider within 18 months",
    },
    {"actor": "User", "modality": "ought to", "action": "x", "quote": "must notify"},
]
REFUND_REPLY = [
    {
        "actor": "the Payment Service Provider",
        "modality": "shall",
        "action": "refund the amount",
        "condition": "where an executed Payment Transaction was not authorised",
        "deadline": "",
        "quote": "the Payment Service Provider must refund the amount",
    }
]


@pytest.fixture
def graph(tmp_path):
    g = make_graph(tmp_path)
    yield g
    g.close()


def test_validation_keeps_only_quotes_found_in_the_passage():
    result = obligations.validate(NOTICE, NOTICE_REPLY, "fake-model")
    (ob,) = result.obligations
    assert (ob.actor, ob.modality) == ("Payment Service User", "must")
    assert ob.deadline == "within 13 months"
    assert ob.id.startswith("obligation:p-time-")
    assert len(result.rejected) == 2
    assert "not in the passage" in result.rejected[0]
    assert "modality" in result.rejected[1]


def test_passive_duty_gets_an_unspecified_actor():
    item = {
        "actor": "",
        "modality": "must",
        "action": "notify the provider",
        "quote": "must notify the provider within 13 months",
    }
    (ob,) = obligations.validate(NOTICE, [item]).obligations
    assert ob.actor == obligations.UNSPECIFIED
    empty = obligations.validate(NOTICE, [dict(item, action=" ")])
    assert empty.rejected == ["record 1: action is empty"]


def test_unreadable_reply_is_reported():
    class Broken:
        def complete(self, *args, **kwargs):
            return ("I cannot help with that.", Usage())

    result = obligations.extract(NOTICE, Broken(), "m")
    assert result.obligations == [] and "unreadable" in result.rejected[0]


def test_extract_and_store_links_passage_actor_and_evidence(graph):
    llm = FakeLLM({"must refund": REFUND_REPLY})
    result = obligations.extract_and_store(graph, REFUND, llm, "fake-model")
    (ob,) = result.obligations
    assert ob.modality == "must" and ob.actor == "Payment Service Provider"
    assert ob.condition.startswith("where an executed")
    assert result.stored is False

    (from_passage,) = graph.relations.list(type="FROM_PASSAGE", from_entity=ob.id).items
    assert from_passage.to_entity == "passage:p-src"
    (ev,) = graph.relations.evidence(from_passage.id).items
    assert ev.source_id == "p-src" and ev.quote == ob.quote
    assert REFUND.text[ev.start_offset : ev.end_offset] == ob.quote
    (binds,) = graph.relations.list(type="BINDS", from_entity=ob.id).items
    # "Payment Service Provider" is not a defined term in the fixture, so an Actor is made.
    assert binds.to_entity == "actor:payment-service-provider"
    assert graph.entities.get(binds.to_entity).type == "Actor"

    again = obligations.extract_and_store(graph, REFUND, llm, "fake-model")
    assert again.stored is True and [o.id for o in again.obligations] == [ob.id]
    assert len(llm.calls) == 1


def test_actor_links_to_a_defined_term(tmp_path):
    from niyam.types import Passage

    defined = Passage(
        pid="def", document_id=3, passage_id="1.1", text='"Payment Service User" means a user.'
    )
    g = make_graph(tmp_path, [*CORPUS, defined])
    try:
        result = obligations.extract_and_store(g, NOTICE, FakeLLM({"13 months": NOTICE_REPLY}), "m")
        assert result.obligations[0].actor_entity == "term:payment-service-user"
    finally:
        g.close()


def test_store_writes_the_passage_when_the_graph_lacks_it(tmp_path):
    from niyam.trust.service import open_graph

    g = open_graph(local=tmp_path / "empty.kuzu")
    try:
        found = obligations.validate(NOTICE, NOTICE_REPLY, "m")
        obligations.store(g, NOTICE, found)
        assert g.entities.get("passage:p-time").properties["text"] == NOTICE.text
        assert [o.id for o in obligations.stored(g, "p-time")] == [found.obligations[0].id]
    finally:
        g.close()


def test_register_filters(graph):
    llm = FakeLLM({"must refund": REFUND_REPLY, "13 months": NOTICE_REPLY})
    obligations.extract_and_store(graph, REFUND, llm, "m")
    obligations.extract_and_store(graph, NOTICE, llm, "m")
    assert len(obligations.register(graph)) == 2
    assert [o.pid for o in obligations.register(graph, actor="service user")] == ["p-time"]
    assert obligations.register(graph, modality="may") == []
    assert len(obligations.register(graph, document_id=3, limit=1)) == 1


def test_refresh_replaces_records_the_new_run_no_longer_finds(graph):
    obligations.extract_and_store(graph, NOTICE, FakeLLM({"13 months": NOTICE_REPLY}), "m")
    changed = [dict(NOTICE_REPLY[0], action="notify its provider")]
    result = obligations.extract_and_store(
        graph, NOTICE, FakeLLM({"13 months": changed}), "m", refresh=True
    )
    assert [o.action for o in obligations.stored(graph, "p-time")] == ["notify its provider"]
    assert result.stored is False
