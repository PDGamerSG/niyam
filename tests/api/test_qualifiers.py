"""The `check_exceptions` option on POST /ask, with fakes. No database, network or key.

The fake graph keeps SelfGraph's full entity ids ("passage:...", "document:...") and,
like the Bolt helper, prefixes every lookup with "passage:". The passage texts are the
real ADGM COBS 19.19.1 and 20.12 clauses.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from niyam.answer.prompt import build_answer_prompt
from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.graph.backend import DEFAULT_RELATIONS, active_read
from niyam.graph.citations import Edge
from niyam.graph.qualifiers import _sibling, apply_check
from niyam.types import Answer, Passage, PathStep, Retrieval, RetrievedPassage, Usage

COBS = 3
TEXTS = {
    "p-1919": ("19.19", "Liability. Payment Service Provider's liability for unauthorised Payment"),
    "c1": (
        "19.19.1.(1)",
        "Subject to Rules 19.17.1, 19.17.2 and 19.18.1, where an executed Payment Transaction "
        "was not authorised, the Payment Service Provider must refund the amount.",
    ),
    "c2": (
        "19.19.1.(2)",
        "The Payment Service Provider must provide a refund under (1) as soon as practicable, "
        "and in any event no later than the end of the day following the day on which it "
        "becomes aware of the unauthorised Payment Transaction.",
    ),
    "c3": (
        "19.19.1.(3)",
        "The requirement to provide a refund in accordance with (2) does not apply where the "
        "Payment Service Provider has reasonable grounds to suspect fraudulent behaviour by "
        "the Payment Service User.",
    ),
    "c4": (
        "19.19.1.(4)",
        "When crediting a Payment Account under (1), a Payment Service Provider must ensure "
        "that the Credit Value Date is no later than the date the amount was debited.",
    ),
    "c5": (
        "19.19.1.(5)",
        "Where an unauthorised Payment Transaction was initiated through a Payment Initiation "
        "Service Provider, the account servicing Payment Service Provider must comply with (1).",
    ),
    # Names (2), but its "except where" limits this clause, not (2).
    "c6": (
        "19.19.1.(6)",
        "Subject to (2), except where the Payer has acted fraudulently, the Payer is not "
        "liable for any losses incurred in respect of an unauthorised Payment Transaction.",
    ),
    # Same parent, another rule: names "(1)" in limiting words, but not 19.19.1's clause.
    "d1": (
        "19.19.2.(1)",
        "The requirement in (1) does not apply where the Payer has acted fraudulently in "
        "relation to the Payment Transaction.",
    ),
    "t1": (
        "20.12.1",
        "Where a Third Party Transaction was unauthorised, the Third Party Provider must "
        "refund the amount of the transaction to the Customer.",
    ),
    "t2": (
        "20.12.2",
        "The Third Party Provider must provide a refund under Rule 20.12.1 as soon as "
        "practicable, and in any event no later than the end of the following day.",
    ),
    "t3": (
        "20.12.3",
        "The requirement to provide a refund within the timeframe prescribed in Rule 20.12.2 "
        "does not apply where the Third Party Provider has reasonable grounds to suspect "
        "fraudulent behaviour by the Customer.",
    ),
    "s1": (
        "6.1.1",
        "Subject to Rule 6.2.1, an Authorised Person must keep records of each Client order "
        "for at least six years.",
    ),
    "s2": (
        "6.2.1",
        "An Authorised Person may keep the records in electronic form if they can "
        "be reproduced on paper on request.",
    ),
}
FILLER = {
    f"f{i}": (f"{i + 1}.1", f"Filler rule {i}: an Authorised Person must keep adequate records.")
    for i in range(9)
}
CORPUS = [
    Passage(pid=pid, document_id=COBS if not pid.startswith("f") else 7, passage_id=num, text=text)
    for pid, (num, text) in {**TEXTS, **FILLER}.items()
]
BY_PID = {p.pid: p for p in CORPUS}

EDGES = [
    *[
        (f"passage:{c}", "PART_OF", "passage:p-1919", {})
        for c in ("c1", "c2", "c3", "c4", "c5", "c6")
    ],
    ("passage:d1", "PART_OF", "passage:p-1919", {}),
    *[(f"passage:{t}", "PART_OF", "document:3", {}) for t in ("t1", "t2", "t3", "s1", "s2")],
    *[(f"passage:{f}", "PART_OF", "document:7", {}) for f in FILLER],
    ("passage:t2", "REFERS_TO", "passage:t1", {"citation": "Rule 20.12.1", "evidence": "x"}),
    ("passage:t3", "REFERS_TO", "passage:t2", {"citation": "Rule 20.12.2", "evidence": "x"}),
    ("passage:s1", "REFERS_TO", "passage:s2", {"citation": "Rule 6.2.1", "evidence": "x"}),
]


class PrefixedGraph:
    """Answers like `HydraBackend`: lookups are by "passage:<pid>", results drop that prefix."""

    def __init__(self, edges=EDGES, fail_on: str | None = None):
        self.edges = edges
        self.fail_on = fail_on
        self.calls: list[tuple[str, list[str], tuple[str, ...]]] = []

    def _read(self, kind, pids, relations):
        keys = ["passage:" + pid for pid in dict.fromkeys(pids)]
        self.calls.append((kind, keys, tuple(relations)))
        if self.fail_on == kind:
            raise RuntimeError("HydraDB read timeout after 2s")
        end = 0 if kind == "out" else 2
        rows = [e for e in self.edges if e[end] in keys and e[1] in relations]
        stamp = active_read.get()
        if stamp is not None:
            stamp.record(
                label=kind,
                kind="cypher",
                ms=0.1,
                rows=len(rows),
                consistency="causal",
                bookmark="b",
            )
        return [
            Edge(
                from_pid=src.removeprefix("passage:"),
                relation=rel,
                to_pid=dst.removeprefix("passage:"),
                **props,
            )
            for src, rel, dst, props in rows
        ]

    def out_edges(self, pids, relations=DEFAULT_RELATIONS):
        return self._read("out", pids, relations)

    def in_edges(self, pids, relations=DEFAULT_RELATIONS):
        return self._read("in", pids, relations)

    def connections(self, pids):
        return []


def ranking(*pids, paths=None):
    paths = paths or {}
    return [
        RetrievedPassage(
            passage=BY_PID[pid],
            score=1.0 / i,
            rank=i,
            origin="REFERS_TO" if pid in paths else "seed",
            path=paths.get(pid, []),
        )
        for i, pid in enumerate(pids, 1)
    ]


class FixedRetriever:
    def __init__(self, name, passages):
        self.name = name
        self.passages = passages

    def retrieve(self, question, k=10):
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=self.passages[:k],
            meta={"walk": [{"pid": "f8", "admitted": True, "reason": "baseline", "chance": 0.5}]},
        )


class RecordingAnswerer:
    """Builds the real answer prompt and keeps its bytes. Cites every passage."""

    def __init__(self):
        self.prompts: list[bytes] = []
        self.calls = 0

    def answer(self, question, retrieval):
        self.calls += 1
        built = build_answer_prompt(question, retrieval, show_paths=True)
        self.prompts.append((built.system + built.user).encode())
        return Answer(text="Answer [P1].", cited_pids=retrieval.pids, usage=Usage(calls=1))


BASE = ["c2", "f0", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8"]


@pytest.fixture
def make():
    def build(passages=BASE, name="graph_adaptive", graph=None):
        answerer = RecordingAnswerer()
        graph = graph or PrefixedGraph()
        services = Services(
            Settings(),
            passages=CORPUS,
            retrievers={
                "graph_adaptive": FixedRetriever(name, ranking(*passages)),
                "graph": FixedRetriever("graph", ranking(*passages)),
            },
            backend=graph,
            answerer=answerer,
        )
        app.dependency_overrides[get_services] = lambda: services
        return TestClient(app), answerer, graph

    yield build
    app.dependency_overrides.clear()


def ask(client, **extra):
    body = {
        "question": "When must a refund be paid?",
        "language": "en",
        "retriever": "graph_adaptive",
        **extra,
    }
    response = client.post("/ask", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_option_off_keeps_pids_prompt_bytes_and_reads(make):
    client, answerer, graph = make()
    absent = ask(client)
    off = ask(client, check_exceptions=False)
    assert absent["exception_check"] is None and off["exception_check"] is None
    assert [c["pid"] for c in absent["cited"]] == BASE == [c["pid"] for c in off["cited"]]
    assert answerer.prompts[0] == answerer.prompts[1]
    assert len(absent["graph_reads"]) == len(off["graph_reads"])
    # No read is made for the check: only the links among cited rules, once per request.
    assert [kind for kind, _, _ in graph.calls] == ["out", "out"]
    assert answerer.calls == 2


def test_sibling_clause_takes_the_last_place(make):
    client, answerer, graph = make()
    body = ask(client, check_exceptions=True)
    check = body["exception_check"]
    assert check["status"] == "added"
    assert check["anchor_pid"] == "c2" and check["candidate_pid"] == "c3"
    assert check["link"] == "sibling clause" and check["cue"] == "does not apply"
    assert check["displaced_pid"] == "f8" and check["supplied_tag"] == 10
    assert check["quote"] in BY_PID["c3"].text
    assert check["cited"] is True
    assert [c["pid"] for c in body["cited"]] == BASE[:9] + ["c3"]
    added = body["cited"][9]
    assert added["origin"] == "exception_check" and added["path"] == [] and added["tag"] == 10
    prompt = answerer.prompts[0].decode()
    assert "[P10] document 3, passage 19.19.1.(3)\nThe requirement" in prompt
    assert "Filler rule 8" not in prompt
    # The walk's own explanation is kept as the baseline.
    assert body["walk"][0]["pid"] == "f8"
    # Parent lookups use passage keys; the document parent is never looked up.
    assert ("in", ["passage:p-1919"], ("PART_OF",)) in graph.calls
    assert all(
        not key.startswith("passage:document:") for _, keys, _ in graph.calls for key in keys
    )
    assert answerer.calls == 1


def test_incoming_limitation_is_added_without_a_self_citing_path(make):
    client, answerer, _ = make(["t2", *BASE[1:]])
    check = ask(client, check_exceptions=True)["exception_check"]
    assert check["status"] == "added" and check["candidate_pid"] == "t3"
    assert check["link"] == "cites the anchor" and check["cue"] == "does not apply"
    assert "Rule 20.12.2 does not apply" in check["quote"]
    prompt = answerer.prompts[0].decode()
    assert "[P10] document 3, passage 20.12.3\nThe requirement" in prompt
    assert "cited by [P10]" not in prompt


def test_outgoing_condition_keeps_its_edge_direction(make):
    client, answerer, _ = make(["s1", *BASE[1:]])
    body = ask(client, check_exceptions=True)
    check = body["exception_check"]
    assert check["status"] == "added" and check["candidate_pid"] == "s2"
    assert check["link"] == "cited by the anchor" and check["cue"] == "Subject to"
    assert body["cited"][9]["path"][0]["from_pid"] == "s1"
    assert "cited by [P1] via 'x'" in answerer.prompts[0].decode()


def test_candidate_already_supplied_leaves_the_ranking(make):
    pids = ["c2", "f0", "f1", "f2", "c3", "f4", "f5", "f6", "f7", "f8"]
    client, answerer, _ = make(pids)
    check = ask(client, check_exceptions=True)["exception_check"]
    assert check["status"] == "already_supplied"
    assert check["supplied_tag"] == 5 and check["displaced_pid"] is None
    off_client, off_answerer, _ = make(pids)
    ask(off_client)
    assert answerer.prompts == off_answerer.prompts
    assert "[P5] document 3, passage 19.19.1.(3)" in answerer.prompts[0].decode()


@pytest.mark.parametrize("anchor", ["c1", "t1"])
def test_false_siblings_and_plain_links_leave_the_ranking(make, anchor):
    # c1: (4) and (5) name (1) without limiting words; d1 limits "(1)" of another rule;
    # c1's own "Subject to" names three rules at once. t1 is cited without a limit.
    pids = [anchor, *BASE[1:]]
    client, answerer, _ = make(pids)
    body = ask(client, check_exceptions=True)
    assert body["exception_check"]["status"] == "none_found"
    assert body["exception_check"]["candidates_checked"] > 0
    assert [c["pid"] for c in body["cited"]] == pids
    off_client, off_answerer, _ = make(pids)
    ask(off_client)
    assert answerer.prompts == off_answerer.prompts


def test_failed_read_keeps_the_answer(make):
    client, answerer, _ = make(graph=PrefixedGraph(fail_on="in"))
    body = ask(client, check_exceptions=True)
    check = body["exception_check"]
    assert check["status"] == "not_run"
    assert "timeout" in check["warnings"][0]
    assert body["degraded"] is True
    assert [c["pid"] for c in body["cited"]] == BASE
    assert answerer.calls == 1


def test_other_retriever_or_k_is_not_run(make):
    client, _, graph = make()
    body = ask(client, check_exceptions=True, retriever="graph")
    assert body["exception_check"]["status"] == "not_run"
    assert "graph_adaptive" in body["exception_check"]["reason"]
    body = ask(client, check_exceptions=True, k=5)
    assert body["exception_check"]["status"] == "not_run"
    assert [c["pid"] for c in body["cited"]] == BASE[:5]


def test_no_swap_when_the_last_passage_carries_a_path():
    # f8 is the passage f7 was reached through, so it cannot give up its place.
    step = PathStep(from_pid="f8", relation="REFERS_TO", to_pid="f7", evidence="Rule 9.1")
    retrieval = Retrieval(
        question="q", retriever="graph_adaptive", passages=ranking(*BASE, paths={"f7": [step]})
    )
    out, result = apply_check(retrieval, PrefixedGraph(), BY_PID, 10)
    assert out is retrieval
    assert result.status == "not_run" and result.candidate_pid == "c3"


def test_short_retrieval_appends_without_displacing():
    retrieval = Retrieval(question="q", retriever="graph_adaptive", passages=ranking("c2", "f0"))
    out, result = apply_check(retrieval, PrefixedGraph(), BY_PID, 10)
    assert result.status == "added" and result.displaced_pid is None
    assert out.pids == ["c2", "f0", "c3"] and [p.rank for p in out.passages] == [1, 2, 3]
    assert out.meta["exception_check"]["baseline_pids"] == ["c2", "f0"]


def test_a_sibling_must_limit_the_anchor_clause_itself():
    assert _sibling(BY_PID["c3"], BY_PID["c2"], 1).cue == "does not apply"
    assert _sibling(BY_PID["c6"], BY_PID["c2"], 1) is None
    assert _sibling(BY_PID["d1"], BY_PID["c1"], 1) is None
