import pytest

from niyam.graph import adaptive
from niyam.graph.adaptive import (
    SEED_FEATURES,
    WALK_FEATURES,
    AdaptiveGraphRetriever,
    Scorer,
    Settings,
    load_weights,
)
from niyam.graph.backend import MemoryBackend
from niyam.graph.citations import Edge
from niyam.retrieve.bm25 import BM25Retriever
from niyam.retrieve.registry import RETRIEVERS
from niyam.types import Passage, Retriever

TEXTS = [
    "redress refund payment redress",  # 0: best match
    "redress claim",  # 1
    "redress notice",  # 2
    "deadline thirteen months",  # 3: cited by 0 with confidence 1
    "exemptions apply",  # 4: cited by 0 with confidence 0.2
    "appeal process",  # 5: cites 0 with confidence 1
]


def make_passages():
    return [
        Passage(pid=str(i), passage_id=f"1.{i}", document_id=3, text=text)
        for i, text in enumerate(TEXTS)
    ]


def edge(src, dst, confidence=1.0):
    return Edge(
        from_pid=src,
        to_pid=dst,
        relation="REFERS_TO",
        evidence=f"see Rule 1.{dst}",
        citation=f"Rule 1.{dst}",
        confidence=confidence,
    )


EDGES = [edge("0", "3"), edge("0", "4", 0.2), edge("5", "0"), edge("0", "missing")]

# Every seed outside the protected ones has a chance of 0.5. A walked passage has a
# chance of about 0.99 over a confidence 1 edge and about 0.05 over a confidence 0.2 edge.
SEEDS = Scorer(dict.fromkeys(SEED_FEATURES, 0.0), 0.0)
WALK = Scorer({**dict.fromkeys(WALK_FEATURES, 0.0), "confidence": 10.0}, -5.0)


def make(max_walked=5, edges=EDGES):
    passages = make_passages()
    return AdaptiveGraphRetriever(
        BM25Retriever(passages),
        MemoryBackend(edges),
        passages,
        seed_scorer=SEEDS,
        walk_scorer=WALK,
        settings=Settings(protect=1, pool=3, walk_from=3, max_walked=max_walked),
    )


def walk_rows(result):
    return {row["pid"]: row for row in result.meta["walk"]}


def test_admits_likely_passages_and_rejects_weak_ones():
    retriever = make()
    assert isinstance(retriever, Retriever)
    result = retriever.retrieve("redress", k=3)
    assert result.pids == ["0", "3", "5"]
    rows = walk_rows(result)
    assert rows["3"]["admitted"] and rows["5"]["admitted"]
    assert not rows["4"]["admitted"]
    assert rows["4"]["reason"].startswith("not added: chance 0.047 is below 0.993")
    assert rows["3"]["reason"].startswith("added: chance 0.993 beats search result #")
    assert {r["pid"] for r in result.meta["replaced_seeds"]} == {"1", "2"}


def test_walked_passages_keep_origin_path_and_direction():
    result = make().retrieve("redress", k=3)
    seed, cited, citing = result.passages
    assert seed.origin == "seed" and seed.path == []
    assert cited.origin == citing.origin == "REFERS_TO"
    assert cited.path == [EDGES[0]]
    # A reverse walk keeps the citation in its original direction.
    assert citing.path == [EDGES[2]] and citing.path[0].from_pid == "5"
    rows = walk_rows(result)
    assert rows["3"]["direction"] == "cited by the seed"
    assert rows["5"]["direction"] == "cites the seed"
    assert rows["3"]["via"] == "0" and rows["3"]["via_rank"] == 1
    assert rows["3"]["citation"] == "Rule 1.3"
    assert set(rows["3"]["features"]) == set(WALK_FEATURES)


def test_cap_limits_walked_passages_and_says_so():
    result = make(max_walked=1).retrieve("redress", k=3)
    assert result.pids[:2] == ["0", "3"]
    assert result.pids[2] in {"1", "2"}
    rows = walk_rows(result)
    assert rows["5"]["reason"] == "not added: the walk may add at most 1"
    assert not rows["5"]["admitted"]
    assert sum(r["admitted"] for r in rows.values()) == 1


def test_no_walk_returns_the_search_ranking():
    passages = make_passages()
    plain = BM25Retriever(passages).retrieve("redress", k=3)

    def same_ranking(result):
        # Passages "1" and "2" have equal keyword scores in this corpus, and the
        # order of a tie is not fixed across platforms. Compare the top result and
        # the set, and check the scores still run from high to low.
        scores = [p.score for p in result.passages]
        return (
            result.pids[0] == plain.pids[0]
            and sorted(result.pids) == sorted(plain.pids)
            and scores == sorted(scores, reverse=True)
        )

    result = make(edges=[]).retrieve("redress", k=3)
    assert same_ranking(result)
    assert result.meta["walk"] == []
    assert same_ranking(make(max_walked=0).retrieve("redress", k=3))


def test_free_places_and_empty_questions():
    result = make().retrieve("redress", k=6)
    assert set(result.pids) == {"0", "1", "2", "3", "5", "4"}
    assert walk_rows(result)["4"]["reason"].startswith("added: chance 0.047, a free place")
    assert make().retrieve("redress", k=0).pids == []
    assert make().retrieve("?", k=5).pids == []


def test_seed_linked_to_a_higher_seed():
    retriever = make(edges=[edge("0", "2")])
    plan = retriever.plan("redress", k=3)
    linked = {s.pid: s.features["linked"] for s in plan.seeds}
    assert linked["0"] == 0.0 and linked["2"] == 1.0
    assert plan.seeds[0].features["keyword"] == 1.0


def test_new_words_counts_question_words_the_seed_lacks():
    passages = make_passages()
    retriever = AdaptiveGraphRetriever(
        BM25Retriever(passages),
        MemoryBackend(EDGES),
        passages,
        seed_scorer=SEEDS,
        walk_scorer=WALK,
        settings=Settings(protect=1, pool=1, walk_from=1),
    )
    plan = retriever.plan("redress refund thirteen", k=3)
    assert plan.seeds[0].pid == "0"
    by_pid = {c.pid: c for c in plan.candidates}
    assert by_pid["3"].features["new_words"] > 0
    assert by_pid["4"].features["new_words"] == 0


def test_weights_file_matches_features():
    for kind in ("bm25", "hybrid"):
        seed, walk, settings = load_weights(kind)
        assert set(seed.coef) == set(SEED_FEATURES)
        assert set(walk.coef) == set(WALK_FEATURES)
        assert settings.max_walked >= 1


def test_invalid_settings():
    passages = make_passages()
    with pytest.raises(ValueError):
        AdaptiveGraphRetriever(
            BM25Retriever(passages),
            MemoryBackend([]),
            passages,
            seed_scorer=SEEDS,
            walk_scorer=WALK,
            settings=Settings(protect=5, pool=3),
        )


def test_registered_and_factories(monkeypatch):
    assert RETRIEVERS["graph_adaptive"] == "niyam.graph.adaptive:build_graph_adaptive_retriever"
    assert "graph_hybrid_adaptive" in RETRIEVERS
    import niyam.graph.hydra as hydra
    import niyam.retrieve.hybrid as hybrid

    monkeypatch.setattr(hydra, "open_backend", lambda: MemoryBackend(EDGES))
    passages = make_passages()
    retriever = adaptive.build_graph_adaptive_retriever(passages)
    assert retriever.name == "graph_adaptive"
    assert retriever.retrieve("redress", k=3).pids[0] == "0"
    monkeypatch.setattr(
        hybrid,
        "build_hybrid_retriever",
        lambda ps: hybrid.HybridRetriever(BM25Retriever(ps), BM25Retriever(ps)),
    )
    combined = adaptive.build_graph_hybrid_adaptive_retriever(passages)
    assert combined.name == "graph_hybrid_adaptive"
    assert combined.keywords is combined.seed.bm25
