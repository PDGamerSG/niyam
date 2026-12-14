"""The HydraDB reads behind each /ask: recorded in order and tagged with one request id.

A fake Bolt driver stands in for HydraDB, so the real `HydraBackend` and
`GraphRetriever` run without a database.
"""

from __future__ import annotations

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable
from selfgraph.stores.hydradb import _sk

from niyam.api.app import OPTIONAL_ROUTERS, app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.graph.backend import capture_reads, label_reads, step_slug
from niyam.graph.hydra import HydraBackend
from niyam.graph.retriever import GraphRetriever
from niyam.graph.schema import NAMESPACE
from niyam.retrieve.bm25 import BM25Retriever
from niyam.types import Answer, Passage, Retrieval

SRC = "ddd7b7c2-8a0a-43d4-ab4e-f9dec2d2b012"
MID = "74fba309-e803-4091-943a-510cb845f259"
TGT = "5c21fe85-f19e-4984-bd0b-9f4b0d76bebe"
CORPUS = [
    Passage(pid=SRC, document_id=3, passage_id="19.19.1", text="Refund paid under Rule 19.17.2."),
    Passage(pid=MID, document_id=3, passage_id="19.18", text="Notice of an unauthorised payment."),
    Passage(pid=TGT, document_id=3, passage_id="19.17.2", text="Redress after the refund limit."),
]
EDGES = [(SRC, TGT), (SRC, MID), (MID, TGT)]
KEYS = {_sk(NAMESPACE, "passage:" + p.pid): p.pid for p in CORPUS}
QUESTION = "When must a refund be paid?"


def relation(src: str, dst: str) -> dict:
    return {
        "etype": "REFERS_TO",
        "ns": NAMESPACE,
        "is_current": True,
        "fa": f"passage:{src}",
        "tb": f"passage:{dst}",
        "doc": json.dumps({"properties_json": json.dumps({"citation": "Rule 1"})}),
    }


class FakeResult(list):
    def data(self):
        return list(self)


class FakeSession:
    def __init__(self, driver: FakeDriver):
        self.driver = driver

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def run(self, query, **params):
        self.driver.queries.append(query)
        if self.driver.down:
            raise ServiceUnavailable("connection refused")
        text = query.text
        if "MSpaths" in text:
            return FakeResult(
                {"path": SimpleNamespace(relationships=[relation(a, b)])}
                for a, b in EDGES
                if f"passage:{a}" in text and f"passage:{b}" in text
            )
        pids = {KEYS[key] for key in params.get("ids", []) if key in KEYS}
        incoming = "()-[r:RELATES]->(a:Entity)" in text
        return FakeResult(
            {
                "src": f"passage:{a}",
                "dst": f"passage:{b}",
                "kind": "REFERS_TO",
                "doc": relation(a, b)["doc"],
            }
            for a, b in EDGES
            if (b if incoming else a) in pids
        )

    def last_bookmarks(self):
        return SimpleNamespace(raw_values={"sgk:7"})


class FakeDriver:
    def __init__(self, down: bool = False):
        self.down = down
        self.queries: list = []

    def session(self, **_):
        return FakeSession(self)

    def close(self):
        pass


class CiteAll:
    def answer(self, question: str, retrieval: Retrieval) -> Answer:
        return Answer(text="A refund is due [P1] [P2].", cited_pids=retrieval.pids[:3])


def ask(retriever_name: str, driver: FakeDriver, question: str = QUESTION) -> dict:
    backend = HydraBackend(driver)
    retrievers = {
        "graph": GraphRetriever(BM25Retriever(CORPUS), backend, CORPUS),
        "bm25": BM25Retriever(CORPUS),
    }
    services = Services(
        Settings(), passages=CORPUS, retrievers=retrievers, backend=backend, answerer=CiteAll()
    )
    app.dependency_overrides[get_services] = lambda: services
    try:
        response = TestClient(app).post(
            "/ask", json={"question": question, "language": "en", "retriever": retriever_name}
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    return response.json()


def test_ask_lists_every_read_in_order_with_one_request_id():
    driver = FakeDriver()
    body = ask("graph", driver)
    reads = body["graph_reads"]
    assert [read["label"] for read in reads] == [
        "citation edges from the search results, outgoing",
        "citation edges into the search results, incoming",
        "links among cited rules",
        "multi-hop connections among cited rules (algo.MSpaths)",
    ]
    assert [read["kind"] for read in reads] == ["cypher", "cypher", "cypher", "algo.MSpaths"]
    assert all(read["bookmark"] == "sgk:7" for read in reads)
    assert all(read["consistency"] == "causal" for read in reads)
    assert all(read["ms"] >= 0 for read in reads)
    # The search finds 19.19.1 and 19.17.2; 19.19.1 cites two rules.
    assert reads[0]["rows"] == 2 and all(read["rows"] > 0 for read in reads)

    request_id = body["request_id"]
    assert len(request_id) == 32 and all(read["correlation_id"] == request_id for read in reads)
    assert [q.metadata for q in driver.queries] == [
        {"hydradb.correlation_id": request_id, "hydradb.caller.step": step_slug(read["label"])}
        for read in reads
    ]
    assert driver.queries[2].metadata["hydradb.caller.step"] == "links-among-cited-rules"
    assert body["graph_bookmark"] == "sgk:7"


def test_each_request_gets_its_own_id():
    first, second = ask("graph", FakeDriver()), ask("graph", FakeDriver())
    assert first["request_id"] != second["request_id"]


def test_no_graph_reads_when_the_graph_is_down():
    body = ask("graph", FakeDriver(down=True))
    assert body["retriever_used"] == "bm25"
    assert body["graph_reads"] == []
    assert body["request_id"]


def test_no_graph_reads_for_bm25_with_one_cited_passage():
    body = ask("bm25", FakeDriver(), question="unauthorised notice")
    assert len(body["cited"]) == 1
    assert body["graph_reads"] == []


def test_bm25_still_reports_the_reads_made_after_the_answer():
    body = ask("bm25", FakeDriver())
    assert [read["label"] for read in body["graph_reads"]] == [
        "links among cited rules",
        "multi-hop connections among cited rules (algo.MSpaths)",
    ]


def test_ask_returns_a_coverage_note():
    body = ask("bm25", FakeDriver(), question="Is a GST refund paid in Mumbai?")
    assert body["coverage"]["missing_terms"] == ["GST", "Mumbai"]
    note = body["coverage"]["note"]
    assert note.startswith("Not found anywhere in the ADGM corpus: GST, Mumbai.")
    assert ask("bm25", FakeDriver())["coverage"] == {"missing_terms": [], "note": ""}


def test_reads_without_a_request_id_carry_no_tags():
    driver = FakeDriver()
    backend = HydraBackend(driver)
    with capture_reads() as stamp:
        backend.out_edges([SRC])
    assert driver.queries[0].metadata is None
    assert stamp.reads[0].correlation_id == "" and stamp.reads[0].rows == 2
    backend.out_edges([SRC])
    assert driver.queries[1].metadata is None


def test_label_override_and_strong_reads_keep_every_tag():
    driver = FakeDriver()
    backend = HydraBackend(driver)
    with capture_reads("abc") as stamp, label_reads("my step"):
        backend.query("RETURN 1", consistency="strong")
    assert driver.queries[0].metadata == {
        "hydradb.correlation_id": "abc",
        "hydradb.caller.step": "my-step",
        "hydradb.consistency": "strong",
    }
    assert stamp.reads[0].label == "my step" and stamp.reads[0].consistency == "strong"


def test_failed_reads_are_not_recorded():
    backend = HydraBackend(FakeDriver(down=True))
    with capture_reads("abc") as stamp, pytest.raises(RuntimeError):
        backend.out_edges([SRC])
    assert stamp.reads == [] and stamp.bookmark is None


def test_step_slug():
    assert step_slug("Multi-hop connections (algo.MSpaths)") == "multi-hop-connections-algo-mspaths"
    assert step_slug("...") == "read"


def test_optional_routers_include_insight_and_reports_before_web():
    assert OPTIONAL_ROUTERS.index("niyam.api.routes_insight") < OPTIONAL_ROUTERS.index(
        "niyam.api.routes_web"
    )
    assert OPTIONAL_ROUTERS.index("niyam.api.routes_reports") < OPTIONAL_ROUTERS.index(
        "niyam.api.routes_web"
    )


def test_missing_optional_routers_are_skipped():
    # A fresh interpreter, with both modules made unimportable, still builds the app.
    code = (
        "import sys\n"
        "sys.modules['niyam.api.routes_insight'] = None\n"
        "sys.modules['niyam.api.routes_reports'] = None\n"
        "from niyam.api.app import app\n"
        "print(any(getattr(r, 'path', '') == '/ask' for r in app.routes))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"
