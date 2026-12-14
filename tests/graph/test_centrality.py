"""Centrality on a scratch HydraDB node, with a fake driver, and the snapshot route."""

from __future__ import annotations

import json
import os
from collections import Counter

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from niyam.graph import centrality
from niyam.types import Passage

PASSAGES = [
    Passage(pid=pid, document_id=doc, passage_id=label, text="text")
    for pid, doc, label in [
        ("a", 17, "1"),
        ("b", 17, "2"),
        ("c", 3, "3.1"),
        ("d", 99, "4"),
        ("e", 8, "5"),
    ]
]
PAIRS = [("a", "c"), ("b", "c"), ("d", "c"), ("c", "e"), ("a", "b"), ("a", "c")]


class FakeGraph:
    """Enough of HydraDB's Bolt answers for the queries in centrality.py."""

    def __init__(self, refuse=(), index_after=1):
        self.nodes: dict[int, str] = {}
        self.edges: set[tuple[int, int]] = set()
        self.projected = False
        self.refuse = dict(refuse)
        self.index_after = index_after
        self.project_calls = 0
        self.sequence = 0
        self.batches: list[int] = []

    def answer(self, text: str, params: dict):
        for marker, message in self.refuse.items():
            if marker in text:
                raise RuntimeError(message)
        if text == centrality.NODE_BATCH:
            self.batches.append(len(params["rows"]))
            self.sequence += 1
            self.nodes.update({r["id"]: r["sid"] for r in params["rows"]})
            return []
        if text == centrality.EDGE_BATCH:
            self.batches.append(len(params["rows"]))
            self.sequence += 1
            self.edges.update((r["src"], r["dst"]) for r in params["rows"])
            return []
        if text == centrality.COUNT_EDGES:
            return [{"n": len(self.edges)}]
        if text == centrality.COUNT_NODES:
            return [{"n": len(self.nodes)}]
        if text == centrality.GDS_VERSION:
            return [{"version": "2.13.0"}]
        if text == centrality.DEGREE:
            counts = Counter(dst for _, dst in self.edges)
            rows = [{"id": i, "degree": n} for i, n in counts.items()]
            return sorted(rows, key=lambda r: (-r["degree"], r["id"]))[: params["limit"]]
        if text == centrality.EXISTS:
            return [{"exists": self.projected}]
        if text == centrality.DROP:
            self.projected = False
            return [{"graphName": centrality.GRAPH_NAME}]
        if text == centrality.PROJECT:
            self.project_calls += 1
            if self.project_calls < self.index_after:
                raise RuntimeError("no index generation for type CITES yet")
            self.projected = True
            return [
                {
                    "graphName": centrality.GRAPH_NAME,
                    "nodeCount": len(self.nodes),
                    "relationshipCount": len(self.edges),
                    "projectMillis": 3,
                }
            ]
        if text == centrality.PAGERANK:
            counts = Counter(dst for _, dst in self.edges)
            return [{"nodeId": i, "score": 0.1 + counts[i]} for i in self.nodes]
        if text.startswith("CALL gds.betweenness.stream"):
            return [
                {"nodeId": i, "score": 2.0 if self.nodes[i] == "passage:c" else 0.0}
                for i in self.nodes
            ]
        raise AssertionError(f"unexpected query {text}")


class FakeDriver:
    def __init__(self, graph: FakeGraph):
        self.graph = graph

    def session(self):
        return FakeSession(self.graph)


class FakeSession:
    def __init__(self, graph):
        self.graph = graph

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, query, **params):
        rows = self.graph.answer(query.text, params)
        return type("Result", (), {"data": lambda self: rows})()

    def last_bookmarks(self):
        bookmark = f"sgk:test:{self.graph.sequence}"
        return type("Bookmarks", (), {"raw_values": frozenset({bookmark})})()


def run(graph: FakeGraph, **options):
    ranking = [{"pid": "c", "citations": 3}, {"pid": "b", "citations": 1}]
    return centrality.compute(
        centrality.Scratch(FakeDriver(graph)),
        PASSAGES,
        PAIRS,
        source={"bookmark": "sgk:main:136"},
        ranking=ranking,
        wait=0,
        **options,
    )


def test_writes_labels_then_edges_in_batches_and_reruns_add_nothing(monkeypatch):
    monkeypatch.setattr(centrality, "BATCH", 2)
    graph = FakeGraph()
    first = run(graph)
    assert first["errors"] == {}
    assert first["scratch"]["edges_before"] == 0
    assert first["scratch"]["edges_after"] == 5  # The duplicate pair counts once.
    assert first["scratch"]["passage_nodes"] == 5
    assert max(graph.batches) <= 2
    assert all(sid.startswith("passage:") for sid in graph.nodes.values())

    second = run(graph)
    assert second["scratch"]["new_edges"] == 0
    assert second["scratch"]["edges_before"] == second["scratch"]["edges_after"] == 5
    assert second["source_bookmark"] == "sgk:main:136"
    assert second["scratch_bookmark"].startswith("sgk:test:")


def test_ranks_each_measure_with_the_other_two_beside_it():
    snapshot = run(FakeGraph())
    top = snapshot["top"]
    assert [r["pid"] for r in top["in_degree"][:2]] == ["c", "b"]
    first = top["pagerank"][0]
    assert first == {
        "rank": 1,
        "pid": "c",
        "document_id": 3,
        "document": "COBS",
        "passage_id": "3.1",
        "pagerank": 3.1,
        "betweenness": 2.0,
        "in_degree": 3,
    }
    assert top["betweenness"][0]["pid"] == "c"
    assert top["in_degree"][0]["document"] == "COBS"
    assert {r["pid"]: r["document"] for r in top["pagerank"]}["d"] == "Document 99"
    assert snapshot["degree_check"] == {"compared": 2, "equal": 2, "mismatches": []}
    assert snapshot["gds_version"] == "2.13.0"
    assert snapshot["scratch"]["betweenness_sampling_size"] == len(PASSAGES)
    assert set(snapshot["timings_ms"]) >= {"write", "algo_degree", "gds_project", "gds_pagerank"}


def test_projection_waits_for_the_first_index_generation():
    graph = FakeGraph(index_after=3)
    sleeps = []
    projection = centrality.project(
        centrality.Scratch(FakeDriver(graph)), 0, wait=60, sleep=sleeps.append
    )
    assert projection["attempts"] == 3
    assert len(sleeps) == 2


def test_a_refused_procedure_keeps_its_exact_error_and_no_numbers():
    refusal = "OpenCypher query is not supported yet: betweenness refused"
    snapshot = run(FakeGraph(refuse={"gds.betweenness": refusal}))
    assert snapshot["errors"] == {"gds_betweenness": f"RuntimeError: {refusal}"}
    assert snapshot["top"]["pagerank"][0]["betweenness"] is None
    assert "betweenness" not in snapshot["top"]
    with pytest.raises(LookupError, match="betweenness refused"):
        centrality.ranked(snapshot, "betweenness", 10)


def test_a_failed_projection_skips_both_algorithms():
    snapshot = run(FakeGraph(refuse={"gds.graph.project": "projection refused"}))
    assert snapshot["errors"]["gds_project"] == "RuntimeError: projection refused"
    assert snapshot["errors"]["gds_pagerank"] == "not run: the projection failed"
    assert snapshot["top"]["in_degree"][0]["pagerank"] is None


def test_cli_refuses_the_main_node_as_scratch():
    from niyam.cli import app

    result = CliRunner().invoke(
        app, ["graph", "centrality", "--scratch-uri", os.environ["NIYAM_HYDRADB_URI"]]
    )
    assert result.exit_code != 0
    assert "main node" in result.output


def test_the_packaged_snapshot_has_every_measure():
    snapshot = centrality.load_snapshot()
    for measure in centrality.MEASURES:
        rules = centrality.ranked(snapshot, measure, 50)
        assert len(rules) == 50
        assert [r["rank"] for r in rules] == list(range(1, 51))
        assert all(r["in_degree"] is not None for r in rules)
    assert snapshot["scratch"]["edges_after"] == 14134


@pytest.fixture
def client(tmp_path, monkeypatch):
    from niyam.api.routes_insight import router

    snapshot = run(FakeGraph())
    path = tmp_path / "centrality.json"
    path.write_text(json.dumps(snapshot))
    monkeypatch.setenv("NIYAM_CENTRALITY_FILE", str(path))
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_route_serves_the_snapshot(client):
    body = client.get("/rules/centrality", params={"measure": "in_degree", "limit": 2}).json()
    assert body["measure"] == "in_degree"
    assert body["gds_version"] == "2.13.0"
    assert body["source_bookmark"] == "sgk:main:136"
    assert [r["rank"] for r in body["rules"]] == [1, 2]
    assert body["rules"][0] == {
        "rank": 1,
        "pid": "c",
        "document": "COBS",
        "passage_id": "3.1",
        "pagerank": 3.1,
        "betweenness": 2.0,
        "in_degree": 3,
    }
    assert "gds_pagerank" in body["timings_ms"]


def test_route_rejects_unknown_measures_and_large_limits(client):
    assert client.get("/rules/centrality", params={"measure": "closeness"}).status_code == 422
    assert client.get("/rules/centrality", params={"limit": 51}).status_code == 422


def test_route_explains_a_missing_snapshot(tmp_path, monkeypatch):
    from niyam.api.routes_insight import router

    monkeypatch.setenv("NIYAM_CENTRALITY_FILE", str(tmp_path / "missing.json"))
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/rules/centrality")
    assert response.status_code == 404
    assert "niyam graph centrality" in response.json()["detail"]


def test_route_explains_a_measure_that_was_not_computed(tmp_path, monkeypatch):
    from niyam.api.routes_insight import router

    snapshot = run(FakeGraph(refuse={"gds.pageRank": "pagerank refused"}))
    path = tmp_path / "centrality.json"
    path.write_text(json.dumps(snapshot))
    monkeypatch.setenv("NIYAM_CENTRALITY_FILE", str(path))
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/rules/centrality", params={"measure": "pagerank"})
    assert response.status_code == 404
    assert "pagerank refused" in response.json()["detail"]


@pytest.mark.live
def test_live_scratch_node_counts_every_citation():
    """Needs NIYAM_SCRATCH_URI and NIYAM_SCRATCH_TOKEN for a node that the CLI filled."""
    from neo4j import GraphDatabase

    uri = os.getenv("NIYAM_SCRATCH_URI")
    if not uri:
        pytest.skip("Set NIYAM_SCRATCH_URI to a scratch node filled by 'niyam graph centrality'")
    token = os.getenv("NIYAM_SCRATCH_TOKEN", "local-development-token-32-bytes")
    with GraphDatabase.driver(uri, auth=("neo4j", token)) as driver:
        scratch = centrality.Scratch(driver)
        assert centrality.count(scratch, centrality.COUNT_EDGES) == 14134
        assert scratch.run(centrality.GDS_VERSION)[0]["version"] == "2.13.0"
        rows = scratch.run(centrality.DEGREE, limit=5)
        assert len(rows) == 5
        assert rows[0]["degree"] >= rows[-1]["degree"]
