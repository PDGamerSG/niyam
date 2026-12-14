from niyam.graph.backend import MemoryBackend
from niyam.graph.citations import Edge
from niyam.graph.retriever import GraphRetriever
from niyam.retrieve.bm25 import BM25Retriever
from niyam.types import Passage, Retriever


def make_passages():
    return [
        Passage(pid=str(i), passage_id=str(i), document_id=3, text=text)
        for i, text in enumerate(["redress", "deadline", "appeal", "exemptions"])
    ]


def edge(src, dst, confidence=1):
    return Edge(
        from_pid=src,
        to_pid=dst,
        relation="REFERS_TO",
        evidence=f"See Rule {dst}",
        confidence=confidence,
    )


def test_walk_in_both_directions_and_budget():
    passages = make_passages()
    edges = [edge("0", "1"), edge("2", "0"), edge("0", "3", 0.2), edge("0", "missing")]
    graph = GraphRetriever(BM25Retriever(passages), MemoryBackend(edges), passages)
    assert isinstance(graph, Retriever)
    result = graph.retrieve("redress", k=3)
    assert result.pids == ["0", "1", "2"]
    assert [p.rank for p in result.passages] == [1, 2, 3]
    seed, cited, citing = result.passages
    assert seed.origin == "seed" and not seed.path
    assert cited.origin == citing.origin == "REFERS_TO"
    assert cited.path == [edges[0]] and citing.path == [edges[1]]
    assert graph.retrieve("redress", k=0).pids == []
    assert graph.retrieve("?", k=5).pids == []


def test_two_hops_exclude_cycles_and_missing_endpoints():
    passages = make_passages()
    links = [edge("0", "1"), edge("1", "2"), edge("1", "0"), edge("1", "missing")]
    graph = GraphRetriever(BM25Retriever(passages), MemoryBackend(links), passages, hops=2)
    result = graph.retrieve("redress")
    assert result.pids == ["0", "1", "2"]
    assert result.passages[-1].path == links[:2]


def test_batch_seeds_once_per_direction():
    class RecordingBackend(MemoryBackend):
        def out_edges(self, pids, *args):
            calls.append(("out", pids))
            return super().out_edges(pids, *args)

        def in_edges(self, pids, *args):
            calls.append(("in", pids))
            return super().in_edges(pids, *args)

    calls = []
    passages = make_passages()
    graph = GraphRetriever(BM25Retriever(passages), RecordingBackend([]), passages, n=2)
    result = graph.retrieve("redress deadline appeal")
    assert calls == [("out", result.pids[:2]), ("in", result.pids[:2])]
    assert all(p.origin == "seed" for p in result.passages)
