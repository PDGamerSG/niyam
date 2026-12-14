import json

import numpy as np
import pytest

from niyam.config import Settings
from niyam.eval.general import COMPARISONS, DEFAULT_RETRIEVERS
from niyam.graph import hydra
from niyam.graph.adaptive import (
    SEED_FEATURES,
    WALK_FEATURES,
    WEIGHTS_FILE,
    Scorer,
    load_weights,
)
from niyam.graph.backend import MemoryBackend
from niyam.retrieve import vector
from niyam.retrieve.hybrid import CANDIDATE_DEPTH
from niyam.retrieve.registry import build_retriever
from niyam.types import Passage, PathStep

NAME = "graph_hybrid_adaptive_vec"
LAST = str(CANDIDATE_DEPTH)
EDGE = PathStep(from_pid="0", relation="REFERS_TO", to_pid=LAST, evidence="Rule 100")


@pytest.fixture
def retriever(tmp_path, monkeypatch):
    class Encoder:
        def __init__(self, **kwargs):
            self.queries = []

        def passage_embed(self, texts, batch_size):
            for text in texts:
                # Cosines run from 0.8 to 0.4. The last passage misses the dense top 100.
                x = 0.8 - 0.4 * int(text) / CANDIDATE_DEPTH
                yield np.array([x, np.sqrt(1 - x**2)])

        def query_embed(self, query):
            self.queries.append(query)
            yield np.array([0.0 if query.endswith("zero") else 2.0, 0.0])

    settings = Settings(NIYAM_CACHE_DIR=tmp_path, NIYAM_EMBED_MODEL="BAAI/bge-base-en-v1.5")
    monkeypatch.setattr(vector, "get_settings", lambda: settings)
    monkeypatch.setattr(vector, "TextEmbedding", Encoder)
    monkeypatch.setattr(hydra, "open_backend", lambda: MemoryBackend([EDGE]))
    passages = [
        Passage(pid=str(i), passage_id=str(i), document_id=1, text=str(i))
        for i in range(CANDIDATE_DEPTH + 1)
    ]
    return build_retriever(NAME, passages)


def test_scores_the_whole_corpus_once_per_question(retriever):
    plan = retriever.plan("refund")
    assert retriever.seed.vector._encoder.queries == [vector.BGE_QUERY + "refund"]
    assert plan.seeds[0].features["vector"] == 1.0
    assert plan.seeds[1].features["vector"] == pytest.approx(0.995)
    (candidate,) = plan.candidates
    assert candidate.pid == LAST and candidate.features["vector"] == pytest.approx(0.5)
    assert candidate.features["keyword"] == 0
    zero = retriever.plan("zero")
    assert all(item.features["vector"] == 0 for item in [*zero.seeds, *zero.candidates])


def test_hybrid_seeds_match_with_and_without_keyword_hits(retriever):
    for question in ("refund", "8", LAST, "zero"):
        expected = retriever.seed.retrieve(question, 20).pids[:10]
        assert [seed.pid for seed in retriever.plan(question).seeds] == expected


def test_both_scorers_use_cosine_and_preserve_the_walk(retriever):
    retriever.seed_scorer = Scorer({"vector": 1}, 0)
    retriever.walk_scorer = Scorer({"vector": 1}, 0.48)
    result = retriever.retrieve("refund")
    assert result.retriever == NAME
    assert result.pids[:3] == ["0", "1", "2"]
    assert len(result.pids) == 10 and "9" not in result.pids
    hit = result.passages[result.pids.index(LAST)]
    assert hit.origin == "REFERS_TO" and hit.path == [EDGE]
    assert result.meta["walk"][0]["features"]["vector"] == 0.5
    retriever.walk_scorer = Scorer({"vector": 1}, 0)
    assert LAST not in retriever.retrieve("refund").pids


def test_vector_weights_and_comparisons(tmp_path):
    seed, walk, _ = load_weights("hybrid_vec")
    assert set(seed.coef) == {*SEED_FEATURES, "vector"}
    assert set(walk.coef) == {*WALK_FEATURES, "vector"}
    assert seed.coef["vector"] and walk.coef["vector"]
    assert NAME in DEFAULT_RETRIEVERS
    assert ("hybrid", NAME) in COMPARISONS
    assert ("graph_hybrid_adaptive", NAME) in COMPARISONS
    bad = json.loads(WEIGHTS_FILE.read_text())
    del bad["seeds"]["hybrid_vec"]["walk"]["coef"]["vector"]
    path = tmp_path / "weights.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="feature lists"):
        load_weights("hybrid_vec", path)
