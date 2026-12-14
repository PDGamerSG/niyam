import numpy as np
import pytest
from typer.testing import CliRunner

from niyam.config import Settings
from niyam.data import load_corpus
from niyam.retrieve import cli, vector
from niyam.retrieve.hybrid import build_hybrid_retriever
from niyam.retrieve.registry import build_retriever
from niyam.types import Retrieval, RetrievedPassage


@pytest.fixture
def encoder(corpus_dir, tmp_path, monkeypatch):
    class FakeEncoder:
        queries = []
        batches = []

        def __init__(self, **kwargs):
            pass

        def passage_embed(self, texts, batch_size):
            self.batches.append(texts)
            for text in texts:
                yield np.array([3.0, 0.0] if "capital" in text else [10.0, 10.0])

        def query_embed(self, query):
            self.queries.append(query)
            yield np.array([2.0, 0.0])

    settings = Settings(NIYAM_CACHE_DIR=tmp_path, NIYAM_DATA_DIR=corpus_dir.parent)
    monkeypatch.setattr(vector, "TextEmbedding", FakeEncoder)
    monkeypatch.setattr(vector, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    return FakeEncoder, settings


def test_cosine_and_cache_identity(corpus_dir, encoder):
    fake, settings = encoder
    passages = load_corpus(corpus_dir)
    for _ in range(2):
        search = build_retriever("vector", passages)
        result = search.retrieve("capital?", k=2)
        assert result.pids == ["p-other", "p-src"]
        assert result.passages[0].score == pytest.approx(1)
        assert result.passages[1].score == pytest.approx(2**-0.5)
        assert result.retriever == "vector"
        assert result.latency_ms > 0
    assert fake.queries == [vector.BGE_QUERY + "capital?"] * 2
    assert len(fake.batches) == 1
    assert set(fake.batches[0]) == {p.text for p in passages}
    passages.reverse()
    assert build_retriever("vector", passages).retrieve("q", 1).pids == ["p-other"]
    passages[0] = passages[0].model_copy(update={"text": "changed"})
    build_retriever("vector", passages)
    settings.embed_model = "different"
    build_retriever("vector", passages).retrieve("q")
    assert fake.queries[-1] == "q"
    assert len(fake.batches) == 4


def test_hybrid_rrf_reuses_components(corpus_dir):
    passages = load_corpus(corpus_dir)

    class Ranked:
        def __init__(self, order):
            self.order = order

        def retrieve(self, question, k):
            assert k == 100
            return Retrieval(
                retriever="fake",
                question=question,
                passages=[
                    RetrievedPassage(passage=passages[i], rank=rank, score=100 - rank)
                    for rank, i in enumerate(self.order, 1)
                ],
            )

    hybrid = build_hybrid_retriever(passages, bm25=Ranked([0, 1]), vector=Ranked([2, 1]))
    result = hybrid.retrieve("q", 2)
    assert result.retriever == "hybrid"
    assert result.pids == ["p-tgt", "p-src"]
    assert result.passages[0].score == pytest.approx(2 / 62)
    assert result.passages[1].rank == 2


def test_index_cli(encoder):
    runner = CliRunner()
    assert runner.invoke(cli.app, ["build"]).exit_code == 0
    result = runner.invoke(cli.app, ["search", "capital", "--retriever", "hybrid", "-k", "1"])
    assert result.exit_code == 0, result.output
    assert "1. p-other" in result.output
    assert len(encoder[0].batches) == 1
