from __future__ import annotations

import json

import pytest
from trust_fixtures import FakeLLM, make_graph
from typer.testing import CliRunner

from niyam.cli import app
from niyam.trust.readiness import save
from niyam.trust.review import citation_id
from niyam.trust.service import TrustService

runner = CliRunner()


@pytest.fixture
def local(tmp_path, monkeypatch, corpus_dir):
    graph = make_graph(tmp_path)
    graph.relations.update(citation_id("p-src", "p-time"), set_properties={"confidence": 0.7})
    graph.close()
    monkeypatch.setenv("NIYAM_DATA_DIR", str(corpus_dir.parent))
    monkeypatch.setenv("NIYAM_RESULTS_DIR", str(tmp_path / "results"))
    from niyam.config import get_settings

    get_settings.cache_clear()
    return str(tmp_path / "graph.kuzu")


def test_queue_review_and_citation(local):
    out = runner.invoke(app, ["trust", "--local", local, "queue"])
    assert out.exit_code == 0, out.output
    assert "1 citation edges wait for review" in out.output
    assert "0.70  p-src -> p-time" in out.output

    out = runner.invoke(
        app, ["trust", "--local", local, "review", "p-src", "p-time", "--approve", "--by", "Asha"]
    )
    assert out.exit_code == 0, out.output
    assert out.output.startswith("approved: p-src -> p-time by Asha")

    out = runner.invoke(app, ["trust", "--local", local, "citation", "p-src", "p-time"])
    record = json.loads(out.output)
    assert record["certified_by"] == "Asha" and record["evidence"][0]["source_id"] == "p-src"

    out = runner.invoke(
        app, ["trust", "--local", local, "review", "p-src", "nope", "--reject", "--by", "Asha"]
    )
    assert out.exit_code == 1


def test_readiness_saved_and_refreshed(local, tmp_path):
    out = runner.invoke(app, ["trust", "--local", local, "readiness"])
    assert out.exit_code == 1
    out = runner.invoke(app, ["trust", "--local", local, "readiness", "--refresh", "--save"])
    assert out.exit_code == 0, out.output
    assert "lint unsupported_fact" in out.output
    out = runner.invoke(app, ["trust", "--local", local, "readiness", "--json"])
    report = json.loads(out.output)
    assert report["counts"]["relation_types"]["REFERS_TO"] == 3
    save(tmp_path / "results", {"ready": True, "lint": {}})
    out = runner.invoke(app, ["trust", "--local", local, "readiness"])
    assert "lint: no problems found" in out.output


def test_obligations_command(local, monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(TrustService, "llm", lambda self: fake)
    out = runner.invoke(app, ["trust", "--local", local, "obligations", "p-src"])
    assert out.exit_code == 0, out.output
    result = json.loads(out.output)
    assert result["obligations"][0]["action"] == "refund the amount"
    out = runner.invoke(app, ["trust", "--local", local, "obligations", "nope"])
    assert out.exit_code == 1
