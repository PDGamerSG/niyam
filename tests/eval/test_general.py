import json
from math import log2

import pytest
from typer.testing import CliRunner

from niyam.config import Settings
from niyam.eval import cli
from niyam.eval import general as runner
from niyam.eval.general_report import render
from niyam.eval.metrics import general_metrics
from niyam.types import PathStep, Retrieval, RetrievedPassage


def test_general_metrics():
    row = general_metrics(["a", "b", "c"], ["a", "x", "b", "a"], k=2)
    assert row["Recall@2"] == pytest.approx(1 / 3)
    assert row["AllGold@2"] == 0
    assert row["MAP@10"] == pytest.approx((1 + 2 / 3) / 3)
    ideal = 1 + 1 / log2(3) + 1 / log2(4)
    assert row["nDCG@10"] == pytest.approx((1 + 1 / log2(4)) / ideal)
    assert general_metrics(["a"], ["b", "a"])["AllGold@10"] == 1
    assert general_metrics(["a"], [])["Recall@10"] == 0
    with pytest.raises(ValueError):
        general_metrics([], ["a"])


class FakeRetriever:
    """bm25-like names return search order; graph names put a walked passage second."""

    def __init__(self, name, passages):
        self.name = name
        self.passages = {p.pid: p for p in passages}

    def retrieve(self, question, k):
        assert k == 10
        order = ["p-src", "p-time", "p-tgt", "p-other"]
        if self.name.startswith("graph"):
            order = ["p-src", "p-tgt", "p-time", "p-other"]
        hits = []
        for rank, pid in enumerate(order[:2], 1):
            walked = self.name.startswith("graph") and pid == "p-tgt"
            step = PathStep(from_pid="p-src", to_pid="p-tgt", relation="REFERS_TO")
            hits.append(
                RetrievedPassage(
                    passage=self.passages[pid],
                    rank=rank,
                    score=1 / rank,
                    origin="REFERS_TO" if walked else "seed",
                    path=[step] if walked else [],
                )
            )
        return Retrieval(question=question, retriever=self.name, passages=hits)


@pytest.fixture
def settings(corpus_dir, tmp_path, monkeypatch):
    lines = (corpus_dir / "passage_corpus.jsonl").read_text().splitlines()
    texts = {row["pid"]: row for row in map(json.loads, lines)}

    def quote(pid):
        row = texts[pid]
        return {
            "DocumentID": row["document_id"],
            "PassageID": row["passage_id"],
            "Passage": row["text"],
        }

    rows = [
        {"QuestionID": "a", "Question": "Refund?", "Passages": [quote("p-src"), quote("p-tgt")]},
        {"QuestionID": "b", "Question": "Notify?", "Passages": [quote("p-time")]},
        {"QuestionID": "c", "Question": "Broken", "Passages": None},
    ]
    folder = corpus_dir.parent / "obliqa-mp"
    folder.mkdir()
    (folder / "ObliQA_MultiPassage_val.json").write_text(json.dumps(rows))
    settings = Settings(
        NIYAM_DATA_DIR=corpus_dir.parent,
        NIYAM_RESULTS_DIR=tmp_path / "results",
        NIYAM_TOP_K=10,
        NIYAM_CORPUS="adgm",
    )
    monkeypatch.setattr(runner, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(runner, "build_retriever", FakeRetriever)
    return settings


def test_run_summary_resume_and_report(settings):
    names = ("bm25", "graph", "graph_adaptive")
    summary = runner.run("obliqa-mp", "dev", retrievers=names)
    assert summary["count"] == 2
    assert summary["mapping"]["questions_unmapped"] == 1
    assert summary["mapping"]["unmapped_ids"] == ["c"]
    bm25 = summary["pipelines"]["bm25"]["metrics"]
    graph = summary["pipelines"]["graph"]["metrics"]
    # bm25 finds p-time for b; graph finds the pair for a.
    assert bm25["AllGold@10"] == 0.5 and graph["AllGold@10"] == 0.5
    assert bm25["Recall@10"] == 0.75 and graph["Recall@10"] == 0.5
    assert graph["walked"] == 1.0 and bm25["walked"] == 0.0
    assert set(summary["pipelines"]["bm25"]["by_gold_count"]) == {"1", "2"}
    pairs = {(t["control"], t["treatment"]) for t in summary["comparisons"]}
    assert pairs == {("bm25", "graph"), ("bm25", "graph_adaptive"), ("graph", "graph_adaptive")}
    test = next(t for t in summary["comparisons"] if t["treatment"] == "graph")
    assert (test["wins"], test["losses"]) == (1, 1)
    assert test["recall_delta"] == pytest.approx(-0.25)
    saved = settings.results_dir / "general-obliqa-mp-dev.json"
    assert json.loads(saved.read_text()) == json.loads(json.dumps(summary))
    records = settings.results_dir / "runs/general-obliqa-mp-dev/graph.jsonl"
    assert len(records.read_text().splitlines()) == 2
    # A second run resumes and writes nothing new.
    assert runner.run("obliqa-mp", "dev", retrievers=names) == summary
    assert saved.read_text() == json.dumps(summary, indent=2) + "\n"
    assert len(records.read_text().splitlines()) == 2

    text = render([summary, summary])
    assert "ObliQA-MP (2)" in text
    assert "| `bm25` | 50.0% [0.0, 100.0] | 50.0% [0.0, 100.0] |" in text
    assert "| ObliQA-MP | `bm25` | `graph` | 1 | 1 |" in text
    assert "dev or limited runs" in text
    assert "--dataset obliqa-mp --split dev" in text


def test_run_rejects_bad_input(settings):
    with pytest.raises(ValueError):
        runner.run("unknown", "dev")
    with pytest.raises(ValueError):
        runner.run("obliqa-mp", "dev", tag="../bad")


def test_cli_general_and_report(settings, tmp_path):
    client = CliRunner()
    result = client.invoke(
        cli.app,
        ["general", "--dataset", "obliqa-mp", "--split", "dev", "--retrievers", "bm25,graph"],
    )
    assert result.exit_code == 0, result.output
    assert "obliqa-mp dev: 2 questions (1 unmapped and left out)" in result.output
    assert "graph: AllGold@10 0.5000" in result.output
    output = tmp_path / "general.md"
    result = client.invoke(
        cli.app, ["general-report", "--tags", "general-obliqa-mp-dev", "--output", str(output)]
    )
    assert result.exit_code == 0, result.output
    assert "Retrieval on ObliQA-XRef, ObliQA and ObliQA-MP" in output.read_text()
    result = client.invoke(cli.app, ["general-report", "--tags", "missing"])
    assert result.exit_code != 0
    result = client.invoke(cli.app, ["general", "--dataset", "nope"])
    assert result.exit_code == 1
