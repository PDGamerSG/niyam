from __future__ import annotations

import pytest
from trust_fixtures import make_graph

from niyam.trust.review import (
    UnknownCitation,
    citation,
    citation_id,
    evidence,
    review,
    review_queue,
    uncertain_edges,
)


@pytest.fixture
def regulation_graph(tmp_path):
    graph = make_graph(tmp_path)
    yield graph
    graph.close()


def test_citation_with_evidence(regulation_graph):
    record = citation(regulation_graph, "p-src", "p-tgt")
    assert record.relation_id == citation_id("p-src", "p-tgt")
    assert record.status == "unreviewed"
    assert record.citation == "Rules 19.17.1 and 19.17.2"
    (ev,) = record.evidence
    assert ev.source_id == "p-src" and ev.quote == record.citation
    assert ev.start_offset == 11
    assert evidence(regulation_graph, "p-src", "p-tgt") == record.evidence
    with pytest.raises(UnknownCitation):
        citation(regulation_graph, "p-tgt", "p-src")


def test_approve_certifies_and_records_a_decision(regulation_graph):
    record = review(regulation_graph, "p-src", "p-tgt", "Asha Rao", "approve", "Checked text")
    assert record.status == "approved"
    assert record.certified_by == "Asha Rao"
    (entry,) = record.reviews
    assert (entry.reviewer, entry.decision, entry.note) == ("Asha Rao", "approve", "Checked text")
    trace = regulation_graph.decisions.get(entry.decision_id)
    assert [s.relation_id for s in trace.steps] == [record.relation_id]
    assert trace.actor_entity == "reviewer:asha-rao"
    assert trace.rationale == "Checked text"


def test_reject_removes_the_mark_and_keeps_the_edge(regulation_graph):
    review(regulation_graph, "p-src", "p-tgt", "Asha Rao", "approve")
    record = review(regulation_graph, "p-src", "p-tgt", "Ben", "reject", "Wrong rule")
    assert record.status == "rejected"
    assert record.certified_by is None
    assert [r.decision for r in record.reviews] == ["approve", "reject"]
    assert record.certifications[0].by == "Asha Rao" and record.certifications[0].until
    assert regulation_graph.relations.get(record.relation_id) is not None


def test_review_validates_input(regulation_graph):
    with pytest.raises(ValueError):
        review(regulation_graph, "p-src", "p-tgt", "Asha", "maybe")
    with pytest.raises(ValueError):
        review(regulation_graph, "p-src", "p-tgt", " ", "approve")
    with pytest.raises(UnknownCitation):
        review(regulation_graph, "p-src", "nope", "Asha", "approve")


def test_queue_lowest_confidence_first_and_drops_reviewed(regulation_graph):
    # Lower the confidence of two edges so the fixture has something to review.
    for pair, score in ((("p-src", "p-time"), 0.7), (("p-tgt", "p-time"), 0.85)):
        rid = citation_id(*pair)
        regulation_graph.relations.update(rid, set_properties={"confidence": score})
    edges = uncertain_edges(regulation_graph)
    assert [(q.from_pid, q.confidence) for q in edges] == [("p-src", 0.7), ("p-tgt", 0.85)]
    queue = review_queue(regulation_graph, limit=1)
    assert queue.pending == 2 and len(queue.items) == 1
    review(regulation_graph, "p-src", "p-time", "Asha", "reject")
    queue = review_queue(regulation_graph, candidates=edges)
    assert [q.from_pid for q in queue.items] == ["p-tgt"]


def test_uncertain_edges_from_text_match_the_graph_ids_and_order():
    from niyam.trust.review import citation_id, uncertain_edges_from_text
    from niyam.types import Passage

    passages = [
        Passage(pid="a", document_id=1, passage_id="1.1.(1)", text="First limb of the rule."),
        Passage(pid="b", document_id=1, passage_id="1.1.(2)", text="Second limb of the rule."),
        Passage(pid="c", document_id=1, passage_id="2.1", text="Subject to Rule 1.1, do this."),
        Passage(pid="d", document_id=1, passage_id="2.2", text="As required by Rule 2.1."),
    ]
    items = uncertain_edges_from_text(passages)
    # "Rule 1.1" has no passage of its own, only two sub-clauses, so the resolver
    # links both with reduced confidence. "Rule 2.1" resolves exactly and is left out.
    assert {(q.from_pid, q.to_pid) for q in items} == {("c", "a"), ("c", "b")}
    assert all(q.confidence < 1.0 for q in items)
    assert items == sorted(items, key=lambda q: (q.confidence, q.from_pid, q.to_pid))
    assert items[0].relation_id == citation_id(items[0].from_pid, items[0].to_pid)
    assert uncertain_edges_from_text(passages, below=0.1) == []
