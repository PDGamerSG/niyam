import json
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from niyam.graph.backend import MemoryBackend, active_read, capture_reads
from niyam.graph.hydra import HydraBackend, open_backend
from niyam.graph.schema import NAMESPACE
from niyam.types import PathStep

# COBS 20.12.3 -> 20.12.2 -> 20.12.1 -> 20.11
A = "ddd7b7c2-8a0a-43d4-ab4e-f9dec2d2b012"
B = "74fba309-e803-4091-943a-510cb845f259"
C = "5c21fe85-f19e-4984-bd0b-9f4b0d76bebe"
D = "de1cdc54-aed6-4399-a033-0c63575707ff"


def step(a, b, relation="REFERS_TO"):
    return PathStep(from_pid=a, to_pid=b, relation=relation, evidence="Rule 1")


def test_memory_walks_are_directed_bounded_and_cycle_free():
    ab, ac, bc, cd = step(A, B), step(A, C), step(B, C), step(C, D)
    graph = MemoryBackend([ab, ac, bc, cd, step(C, A), step(A, D, "PART_OF")])
    assert graph.citation_paths(A, D) == [[ac, cd], [ab, bc, cd]]
    assert graph.citation_paths(A, D, limit=1) == [[ac, cd]]
    assert graph.citation_paths(A, D, max_hops=1) == []
    assert graph.citation_paths(D, A) == []
    assert graph.citation_paths(A, A) == []
    assert graph.connections([A, D, D]) == [[ac, cd]]
    assert graph.connections([]) == []
    assert [x.path for x in graph.dependents(D)] == [[cd], [bc, cd], [ac, cd]]
    assert [x.pid for x in graph.dependents(D, 1)] == [C]
    with pytest.raises(ValueError):
        graph.dependents(D, 4)


def rel(src, dst, **props):
    return {
        "etype": "REFERS_TO",
        "ns": NAMESPACE,
        "is_current": True,
        "fa": f"passage:{src}",
        "tb": f"passage:{dst}",
        "doc": json.dumps({"properties_json": json.dumps({"citation": "Rule 1"})}),
        **props,
    }


def bolt(*paths):
    driver = MagicMock()
    session = driver.session.return_value.__enter__.return_value
    session.run.return_value = [{"path": SimpleNamespace(relationships=p)} for p in paths]
    session.last_bookmarks.return_value.raw_values = {"sgk:1"}
    return HydraBackend(driver), session.run


@pytest.mark.parametrize(
    "bad",
    [
        {"etype": "PART_OF"},
        {"etype": "USES_TERM"},
        {"is_current": False},
        {"ns": "other"},
    ],
)
def test_every_edge_must_be_a_current_citation(bad):
    ab, bc = rel(A, B), rel(B, C)
    invalid = [ab, rel(B, C, **bad)]
    graph, run = bolt(invalid, [ab, bc], [ab, rel(A, C)], [])
    assert graph.citation_paths(A, C) == [[step(A, B), step(B, C)]]
    assert "SPpaths" in str(run.call_args.args[0])
    assert run.call_args.kwargs["hops"] == 4
    assert graph.connections([A, C]) == [[step(A, B), step(B, C)]]
    assert run.call_count == 2
    cypher = str(run.call_args.args[0])
    assert "MSpaths" in cypher and "outgoing" in cypher and f"passage:{A}" in cypher
    graph, run = bolt(invalid[::-1], [bc, ab], [bc], [bc])
    assert [x.path for x in graph.dependents(C)] == [[step(B, C)], [step(A, B), step(B, C)]]
    assert "incoming" in str(run.call_args.args[0]) and run.call_count == 1


def test_connections_rejects_unsafe_literals_before_query():
    graph, run = bolt()
    assert graph.connections([A, A]) == []
    with pytest.raises(ValueError):
        graph.connections([A, B, "x']}) YIELD path RETURN path //"])
    run.assert_not_called()


def test_read_stamps_and_deadlines(monkeypatch):
    graph, run = bolt()
    monkeypatch.setenv("NIYAM_HYDRADB_TIMEOUT_SECONDS", "0.25")
    with capture_reads() as outer:
        graph.citation_paths(A, B)
        assert run.call_args.args[0].timeout == 0.25
        assert outer.bookmark == "sgk:1" and outer.consistency == "causal"
        with capture_reads() as inner:
            graph.query("RETURN 1", paths=True, consistency="strong")
            assert run.call_args.args[0].metadata == {"hydradb.consistency": "strong"}
            assert inner.consistency == "strong"
        assert active_read.get() is outer
    assert active_read.get() is None
    run.side_effect = TimeoutError()
    with pytest.raises(RuntimeError, match="timeout after 0.25s"):
        graph.in_edges([B])


@pytest.mark.live
def test_sp_paths():
    with closing(open_backend()) as graph, capture_reads() as stamp:
        assert graph.citation_paths(A, D, 2) == []
        path = graph.citation_paths(A, D)[0]
        assert [s.evidence for s in path] == [
            "Rule 20.12.2",
            "Rule 20.12.1",
            "Rules 20.10 and 20.11",
        ]
        assert stamp.bookmark and stamp.consistency == "causal"


@pytest.mark.live
def test_ms_paths():
    with closing(open_backend()) as graph:
        paths = graph.connections([A, B, C, D])
        assert len(paths) == 6
        assert any(len(p) == 3 and p[0].from_pid == A and p[-1].to_pid == D for p in paths)


@pytest.mark.live
def test_ss_paths():
    with closing(open_backend()) as graph:
        assert [x.pid for x in graph.dependents(D, 1)] == [C]
        rules = graph.dependents(D)
        assert [(x.pid, x.hops) for x in rules] == [(C, 1), (B, 2), (A, 3)]
        assert [s.to_pid for s in rules[-1].path] == [B, C, D]
