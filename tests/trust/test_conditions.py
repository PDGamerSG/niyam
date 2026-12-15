"""The conditions checklist over a small COBS-like corpus and an in-memory graph."""

from __future__ import annotations

import threading
from types import SimpleNamespace

from niyam.graph.backend import MemoryBackend
from niyam.graph.citations import Edge
from niyam.trust.conditions import MAX_NEIGHBOURS, NO_MATCH, build, find_cues, rule_label
from niyam.types import Passage

R1 = "p-20.12.1"
R2 = "p-20.12.2"
R3 = "p-20.12.3"
N1 = "p-20.10.1"
N2 = "p-20.10.2"
LONG = "p-long"
PLAIN = "p-plain"
MULTI = "p-multi"
A11 = "p-20.11.1"

TEXT = {
    R1: (
        "Third Party Provider's liability. Subject to Rules 20.10 and 20.11, where an "
        "executed Third Party Transaction was not authorised, the Third Party Provider must:\n"
        "(a)\trefund the Customer."
    ),
    R2: (
        "The Third Party Provider must provide a refund under Rule 20.12.1 as soon as "
        "practicable, and in any event no later than the end of the day following the day "
        "on which it has confirmed that the Third Party Transaction was unauthorised."
    ),
    R3: (
        "Third Party Provider's liability for unauthorised Third Party Transactions. The "
        "requirement to provide a refund within the timeframe prescribed in Rule 20.12.2 does "
        "not apply where the Third Party Provider has reasonable grounds to suspect fraudulent "
        "behaviour by the Customer."
    ),
    N1: (
        "Subject to Rule 20.10.2, a Customer is only entitled to redress if it notifies its "
        "Third Party Provider without undue delay, and in any event no later than twelve "
        "months after the date of execution."
    ),
    N2: (
        "Where the Third Party Provider has failed to provide information, the Customer is "
        "entitled to redress even if the Customer has failed to notify within the time "
        "period set out in Rule 20.10.1."
    ),
    A11: "A Third Party Provider must keep evidence of authentication.",
    LONG: ("A Person must keep records of each transaction. " * 30)
    + "The duty in this Rule applies unless the Regulator has granted a waiver.",
    PLAIN: "An Authorised Person must maintain adequate capital resources at all times.",
    MULTI: (
        "A firm must report each breach. Notwithstanding Rule 20.12.2, a firm may delay. "
        "A firm must keep records; provided that the records are kept for six years."
    ),
}
NUMBERS = {
    R1: "20.12.1",
    R2: "20.12.2",
    R3: "20.12.3",
    N1: "20.10.1",
    N2: "20.10.2",
    A11: "20.11.1",
    LONG: "9.1.1",
    PLAIN: "2.1",
    MULTI: "9.2.1",
}
PASSAGES = {
    pid: Passage(pid=pid, document_id=3, passage_id=NUMBERS[pid], text=text)
    for pid, text in TEXT.items()
}


def edge(src: str, dst: str, citation: str) -> Edge:
    return Edge(from_pid=src, to_pid=dst, relation="REFERS_TO", citation=citation, evidence="")


EDGES = [
    edge(R2, R1, "Rule 20.12.1"),
    edge(R3, R2, "Rule 20.12.2"),
    edge(N1, N2, "Rule 20.10.2"),
    edge(N2, N1, "Rule 20.10.1"),
    # One citation of two rules resolves to more than one target.
    edge(R1, N1, "Rules 20.10 and 20.11"),
    edge(R1, A11, "Rules 20.10 and 20.11"),
    edge(MULTI, R2, "Rule 20.12.2"),
]


def backend():
    return MemoryBackend(EDGES)


def check_slices(result):
    for item in result.items:
        text = PASSAGES[item.source_pid].text
        assert text[item.start : item.end] == item.quote
        assert item.start <= item.cue_start < item.cue_end <= item.end
        assert text[item.cue_start : item.cue_end].lower().split() == item.cue.split()


def test_incoming_limitation_names_the_rule_it_limits():
    result = build([R2], passages=PASSAGES, backend=backend)
    check_slices(result)
    incoming = [i for i in result.items if i.direction == "incoming" and i.source_pid == R3]
    assert len(incoming) == 1
    item = incoming[0]
    assert (item.origin_pid, item.source_pid, item.cue) == (R2, R3, "does not apply")
    assert item.target_pid == R2
    assert item.target_label == "COBS 20.12.2"
    assert item.rule_label == "COBS 20.12.3"
    assert item.citation == "Rule 20.12.2"
    # The clause starts after the heading and keeps the dotted address and the negation.
    assert item.quote.startswith("The requirement to provide a refund")
    assert "does not apply" in " ".join(item.quote.split())
    assert item.quote.endswith("behaviour by the Customer.")
    assert item.negation is True
    assert result.graph_checked is True
    assert result.warnings == []


def test_outgoing_condition_of_the_rule_itself_links_its_target():
    result = build([N1], passages=PASSAGES, backend=backend)
    check_slices(result)
    own = [i for i in result.items if i.direction == "self"]
    assert len(own) == 1
    assert own[0].cue == "subject to"
    assert own[0].start == 0
    assert own[0].target_pid == N2
    assert own[0].target_pids == [N2]


def test_ambiguous_or_missing_target_is_null():
    result = build([R2], passages=PASSAGES, backend=backend)
    outgoing = [i for i in result.items if i.direction == "outgoing"]
    assert [i.source_pid for i in outgoing] == [R1]
    assert outgoing[0].target_pid is None
    assert sorted(outgoing[0].target_pids) == sorted([N1, A11])

    alone = build([LONG], passages=PASSAGES, backend=backend)
    assert alone.items[0].target_pid is None
    assert alone.items[0].target_pids == []


def test_cue_late_in_a_long_rule_is_found():
    assert len(PASSAGES[LONG].text) > 1200
    result = build([LONG], passages=PASSAGES, backend=backend)
    check_slices(result)
    assert len(result.items) == 1
    assert result.items[0].cue == "unless"
    assert result.items[0].start > 1200
    assert result.items[0].quote.startswith("The duty in this Rule applies unless")


def test_long_clause_is_cut_but_stays_an_exact_slice():
    text = "Subject to Rule 1.1, " + "a firm must do this and that, " * 40 + "at all times."
    passages = {"x": Passage(pid="x", document_id=7, passage_id="1.2", text=text)}
    result = build(["x"], passages=passages)
    item = result.items[0]
    assert item.clipped is True
    assert len(item.quote) <= 600
    assert text[item.start : item.end] == item.quote
    assert item.rule_label == "GEN 1.2"


def test_several_cues_and_clause_boundaries():
    result = build([MULTI], passages=PASSAGES, backend=backend)
    check_slices(result)
    quotes = {i.cue: i.quote for i in result.items if i.source_pid == MULTI}
    assert quotes["notwithstanding"] == "Notwithstanding Rule 20.12.2, a firm may delay."
    assert quotes["provided that"] == "provided that the records are kept for six years."


def test_repeated_spans_are_returned_once():
    # 20.10.1 and 20.10.2 cite each other, so each is the other's neighbour.
    result = build([N1, N2, N1], passages=PASSAGES, backend=backend)
    check_slices(result)
    spans = [(i.source_pid, i.start, i.end) for i in result.items]
    assert len(spans) == len(set(spans))
    assert result.pids == [N1, N2]
    own = next(i for i in result.items if i.source_pid == N1)
    assert own.direction == "self"
    assert own.origin_pid == N1


def test_incoming_rule_whose_phrase_is_about_something_else_is_left_out():
    # MULTI cites 20.12.2, but only its "notwithstanding" clause names that rule.
    result = build([R2], passages=PASSAGES, backend=backend)
    from_multi = [i for i in result.items if i.source_pid == MULTI]
    assert [i.cue for i in from_multi] == ["notwithstanding"]


def test_unavailable_graph_checks_only_the_given_rules():
    def down():
        raise RuntimeError("HydraDB read timeout after 2s")

    result = build([R2, N1], passages=PASSAGES, backend=down)
    check_slices(result)
    assert result.graph_checked is False
    assert result.checked == 2
    assert {i.direction for i in result.items} == {"self"}
    assert all(i.target_pid is None for i in result.items)
    assert "Graph unavailable (HydraDB read timeout after 2s)" in result.warnings[0]


def test_no_match_message():
    result = build([PLAIN], passages=PASSAGES, backend=backend)
    assert result.items == []
    assert result.message == NO_MATCH == "No matching phrase found in the rules checked."
    assert result.checked == 1


def test_neighbour_cap_and_missing_rules_are_counted_as_skipped():
    hub = Passage(pid="hub", document_id=3, passage_id="1.1", text="A hub rule.")
    passages = {"hub": hub}
    edges = []
    for n in range(MAX_NEIGHBOURS + 2):
        pid = f"in-{n:02d}"
        passages[pid] = Passage(pid=pid, document_id=3, passage_id=f"2.{n}", text="Text.")
        edges.append(edge(pid, "hub", "Rule 1.1"))
    edges.append(edge("hub", "not-in-corpus", "Rule 9.9"))
    result = build(["hub"], passages=passages, backend=lambda: MemoryBackend(edges))
    assert result.checked == 1 + MAX_NEIGHBOURS
    assert result.skipped == 3
    assert "3 linked rule(s) were not checked" in result.warnings[0]


class FakeTrustGraph:
    def __init__(self, stored: dict[str, list[dict]]):
        self._stored = stored
        self.relations = SimpleNamespace(iterate=self._iterate)
        self.entities = SimpleNamespace(get=self._get)

    def _iterate(self, *, type, to_entity, limit):
        pid = to_entity.removeprefix("passage:")
        return [
            SimpleNamespace(from_entity=f"ob:{pid}:{i}")
            for i in range(len(self._stored.get(pid, [])))
        ]

    def _get(self, oid):
        _, pid, index = oid.split(":")
        return SimpleNamespace(id=oid, properties=self._stored[pid][int(index)])


def test_no_stored_duties_and_stored_duties():
    lock = threading.RLock()
    empty = build(
        [R2],
        passages=PASSAGES,
        backend=backend,
        trust_graph=lambda: FakeTrustGraph({}),
        trust_lock=lock,
    )
    assert empty.obligations == []
    assert empty.obligations_status == "none stored"

    duty = {
        "pid": R2,
        "actor": "Third Party Provider",
        "modality": "must",
        "action": "provide a refund",
        "quote": "must provide a refund",
    }
    found = build(
        [R2, N1],
        passages=PASSAGES,
        backend=backend,
        trust_graph=lambda: FakeTrustGraph({R2: [duty]}),
        trust_lock=lock,
    )
    assert found.obligations_status == "stored"
    assert [ob.pid for ob in found.obligations] == [R2]


def test_unreadable_obligations_are_a_warning():
    def down():
        raise RuntimeError("store down")

    result = build([R2], passages=PASSAGES, backend=backend, trust_graph=down)
    assert result.obligations_status == "unavailable"
    assert result.items
    assert any("store down" in w for w in result.warnings)


def test_find_cues_and_labels():
    assert [c[0] for c in find_cues("This does   not apply unless X.")] == [
        "does not apply",
        "unless",
    ]
    assert find_cues("Unlessened text and subjects to nothing.") == []
    assert rule_label(PASSAGES[R2]) == "COBS 20.12.2"
    odd = Passage(pid="z", document_id=3, passage_id="19.19.1.(2)", text="")
    assert rule_label(odd) == "COBS 19.19.1(2)"
    assert rule_label(Passage(pid="q", document_id=99, passage_id="1", text="")) == (
        "Document 99, 1"
    )
    assert rule_label(None, "pid-x") == "pid-x"
