import json
import threading

import pytest
from typer.testing import CliRunner

from niyam.config import Settings
from niyam.eval import cli, runner
from niyam.eval.report import render
from niyam.types import Answer, Grade, PathStep, Retrieval, RetrievedPassage, Usage


class FakeRetriever:
    def __init__(self, name, passages):
        self.name = name
        self.passages = passages

    def retrieve(self, question, k):
        assert threading.current_thread() is threading.main_thread()
        assert k == 10
        hits = [RetrievedPassage(passage=self.passages[0], rank=1, score=1)]
        if self.name.startswith("graph"):
            step = PathStep(from_pid="p-src", to_pid="p-tgt", relation="REFERS_TO")
            hits.append(
                RetrievedPassage(
                    passage=self.passages[1], rank=2, score=0.8, origin=step.relation, path=[step]
                )
            )
        return Retrieval(question=question, retriever=self.name, passages=hits)


class FakeAnswerer:
    def __init__(self):
        self.calls = []

    def answer(self, question, retrieval):
        assert question == retrieval.question
        self.calls.append((retrieval.retriever, question))
        return Answer(
            text="Yes",
            cited_pids=retrieval.pids,
            model="test-answer",
            usage=Usage(input_tokens=24, output_tokens=4, cost_usd=0.02, latency_ms=17, calls=1),
        )


class FakeJudge:
    def grade(self, question, expected_answer, answer):
        assert expected_answer.startswith("Yes.")
        correct = "p-tgt" in answer.cited_pids
        return Grade(
            correct=correct,
            score=float(correct),
            rationale="checked",
            usage=Usage(input_tokens=45, output_tokens=2, cost_usd=0.11, latency_ms=99, calls=1),
        )


@pytest.fixture
def settings(corpus_dir, tmp_path, monkeypatch):
    settings = Settings(
        NIYAM_DATA_DIR=corpus_dir.parent,
        NIYAM_RESULTS_DIR=tmp_path / "results",
        NIYAM_LLM_CONCURRENCY=2,
        NIYAM_ANSWER_MODEL="test-answer",
        NIYAM_JUDGE_MODEL="test-judge",
        NIYAM_TOP_K=10,
        NIYAM_CORPUS="adgm",
        ANTHROPIC_API_KEY=None,
    )
    monkeypatch.setattr(runner, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(runner, "build_retriever", FakeRetriever)
    return settings


def test_all_pipelines_accounting_resume_and_report(settings):
    answerer, judge = FakeAnswerer(), FakeJudge()
    summary = runner.run(answerer=answerer, judge=judge)
    assert len(answerer.calls) == len(runner.DEFAULT_RETRIEVERS)
    path = settings.results_dir / "runs/test/graph.jsonl"
    row = json.loads(path.read_text())
    assert row["item_id"] == "q1"
    assert row["pids"] == row["answer"]["cited_pids"] == ["p-src", "p-tgt"]
    assert row["origins"] == ["seed", "REFERS_TO"]
    assert row["paths"][1][0]["to_pid"] == "p-tgt"
    assert row["answer"]["text"] == "Yes"
    assert row["answer"]["usage"]["input_tokens"] == 24
    assert row["answer"]["usage"]["output_tokens"] == 4
    assert row["grade"]["rationale"] == "checked"
    assert row["grade"]["usage"]["cost_usd"] == 0.11
    assert row["retrieval"]["latency_ms"] > 0
    graph = summary["pipelines"]["graph"]
    assert graph["metrics"]["total_ms_p95"] == 17 + row["retrieval"]["latency_ms"]
    assert graph["metrics"]["cost_usd"] == 0.02
    assert graph["judge_cost_usd"] == 0.11
    assert graph["by_method"]["SCHEMA"]["metrics"]["accuracy"] == 1
    assert graph["by_difficulty_tier"]["challenging"]["count"] == 1
    assert len(summary["comparisons"]) == 4
    assert all(test["wins"] == 1 for test in summary["comparisons"])
    report = render(json.loads((settings.results_dir / "test.json").read_text()))
    assert "0.020000" in report and "0.110000" in report
    assert "| hybrid | graph_hybrid | accuracy |" in report
    assert "| bm25 | graph | Both@10 |" in report
    assert "test-answer" in report and "test-judge" in report

    # A completed run can be summarized without LLM access.
    assert runner.run() == summary
    assert len(path.read_text().splitlines()) == 1
    settings.answer_model = "second-model"
    runner.run(answerer=answerer, judge=judge)
    assert len(answerer.calls) == 2 * len(runner.DEFAULT_RETRIEVERS)
    assert len(path.read_text().splitlines()) == 2


def test_bounded_concurrency_failure_and_resume(settings):
    path = settings.corpus_dir / "test.jsonl"
    item = json.loads(path.read_text())
    path.write_text(
        "".join(json.dumps(dict(item, item_id=f"id{i}", question=str(i))) + "\n" for i in range(3))
    )
    barrier = threading.Barrier(2, timeout=10)

    class FailOnce(FakeAnswerer):
        def answer(self, question, retrieval):
            barrier.wait()
            if question == "0":
                raise RuntimeError("temporary error")
            return super().answer(question, retrieval)

    with pytest.raises(RuntimeError, match="temporary error"):
        runner.run(retrievers=("graph",), answerer=FailOnce(), judge=FakeJudge())
    output = settings.results_dir / "runs/test/graph.jsonl"
    assert json.loads(output.read_text())["item_id"] == "id1"
    with output.open("ab") as handle:
        handle.write(b'{"broken":"\xe2')
    answerer = FakeAnswerer()
    summary = runner.run(retrievers=("graph",), answerer=answerer, judge=FakeJudge())
    assert sorted(answerer.calls) == [("graph", "0"), ("graph", "2")]
    assert summary["count"] == 3
    assert len(output.read_text().splitlines()) == 3


def test_skip_and_strict(settings, monkeypatch, caplog):
    def build(name, passages):
        if name == "graph":
            raise RuntimeError("HydraDB offline")
        return FakeRetriever(name, passages)

    monkeypatch.setattr(runner, "build_retriever", build)
    names = ("bm25", "graph")
    result = runner.run(retrievers=names, no_answers=True)
    assert result["skipped"] == ["graph"]
    assert "Skipping graph: HydraDB offline" in caplog.text
    with pytest.raises(RuntimeError, match="HydraDB offline"):
        runner.run(retrievers=names, no_answers=True, strict=True)
    with pytest.raises(RuntimeError, match="No retrievers"):
        runner.run(retrievers=("graph",), no_answers=True)


def test_retrieval_cli_and_latest_report(settings, tmp_path, monkeypatch):
    client = CliRunner()
    result = client.invoke(
        cli.app,
        [
            "run",
            "--split",
            "dev",
            "--tag",
            "smoke",
            "--limit",
            "1",
            "--no-answers",
            "--retrievers",
            "bm25,graph",
        ],
    )
    assert result.exit_code == 0, result.output
    output = tmp_path / "report.md"
    result = client.invoke(cli.app, ["report", "--output", str(output)])
    assert result.exit_code == 0, result.output
    text = output.read_text()
    assert "smoke.json" in text and "--no-answers" in text
    assert "Retrieval only" in text and "| bm25 | graph | Both@10 |" in text
    assert "| bm25 | graph | accuracy |" not in text
    monkeypatch.setenv("NIYAM_LLM_BACKEND", "anthropic")
    monkeypatch.setattr("niyam.answer.get_settings", lambda: settings)
    result = client.invoke(cli.app, ["run", "--split", "test"])
    assert result.exit_code == 1
    assert "ANTHROPIC_API_KEY" in result.output and "--no-answers" in result.output


def test_real_factories_with_offline_completion_client(settings, monkeypatch):
    from niyam import answer

    models = []

    class Client:
        def complete(self, system, user, model, **kwargs):
            models.append(model)
            text = (
                "ANSWER: Yes [P2]\nCITED: [P2]"
                if model == settings.answer_model
                else '{"label":"correct","rationale":"matches"}'
            )
            return answer.Completion(text, Usage(latency_ms=3, cost_usd=0.01, calls=1))

    monkeypatch.setattr(answer, "get_settings", lambda: settings)
    monkeypatch.setattr(answer, "LLMClient", lambda settings: Client())
    summary = runner.run(retrievers=("graph",))
    assert models == [settings.answer_model, settings.judge_model]
    assert summary["judge_prompt"] == answer.JUDGE_PROMPT
    assert summary["answer_prompt_hash"] == answer.ANSWER_PROMPT_HASH
    assert summary["pipelines"]["graph"]["metrics"]["accuracy"] == 1
    row = json.loads((settings.results_dir / "runs/test/graph.jsonl").read_text())
    assert row["answer"]["cited_pids"] == ["p-tgt"]
    assert row["grade"]["correct"]
