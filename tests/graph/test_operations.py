import json
from unittest.mock import MagicMock

import httpx
import pytest
import respx
from typer.testing import CliRunner

from niyam.config import Settings
from niyam.graph import analytics
from niyam.graph.cli import app
from niyam.graph.hydra import HydraBackend, admin_health


def test_ranking_cache_keeps_bookmark_and_refreshes(tmp_path):
    settings = Settings(NIYAM_CACHE_DIR=tmp_path)
    graph = HydraBackend(MagicMock())
    session = graph.driver.session.return_value.__enter__.return_value
    session.run.return_value.data.return_value = [
        {"sid": "passage:a", "n": 3},
        {"sid": "passage:b", "n": 2},
    ]
    session.last_bookmarks.return_value.raw_values = {"sgk:1"}
    assert analytics.most_cited(graph, settings, 1).rules[0].pid == "a"
    session.last_bookmarks.return_value.raw_values = {"sgk:2"}
    cached = analytics.most_cited(graph, settings)
    assert len(cached.rules) == 2 and cached.graph_bookmark == "sgk:1"
    session.run.assert_called_once()
    query = session.run.call_args.args[0]
    assert "WHERE r.etype = 'REFERS_TO'" in str(query)
    assert "r.is_current = true" in str(query) and "r.ns = $ns" in str(query)
    assert query.timeout == 30
    assert analytics.most_cited(graph, settings, refresh=True).graph_bookmark == "sgk:2"
    assert len(list(tmp_path.glob("*.json"))) == 1


@respx.mock
def test_admin_readiness_and_metrics_independent(monkeypatch):
    monkeypatch.setenv("NIYAM_HYDRADB_ADMIN_URL", "http://node")
    ready = respx.get("http://node/readyz").respond(200)
    metrics = respx.get("http://node/metrics").respond(
        200,
        text="""
graph_query_failed 8
graph_query_failed_by_class{error_class="timeout"} 4
graph_query_failed_by_class{error_class="query"} 2
graph_query_rows_duration_microseconds_sum{scope="x"} 4000
graph_query_rows_duration_microseconds_count{scope="x"} 2
graph_cache_resident_bytes{cache="x"} 100
graph_cache_resident_bytes{cache="y"} 200
graph_cache_resident_bytes{cache="z"} NaN
""",
    )
    assert admin_health() == dict(
        ready=True, query_failures=8, query_timeouts=4, mean_query_ms=2, cache_bytes=300
    )
    metrics.mock(side_effect=httpx.ConnectError("no metrics"))
    assert admin_health() == {"ready": True}
    ready.mock(side_effect=httpx.ConnectTimeout("down"))
    assert admin_health() == {}


@respx.mock
def test_export_only_replaces_file_on_complete_stream(tmp_path, monkeypatch):
    monkeypatch.setenv("NIYAM_HYDRADB_HTTP_URL", "http://node")
    monkeypatch.setenv("NIYAM_HYDRADB_DATABASE", "customer-b")
    endpoint = respx.post("http://node/v1/graphs/customer-b/query")
    doc = json.dumps(
        {"properties_json": json.dumps({"citation": "Rule 1", "evidence": "See Rule 1"})}
    )
    header = {"type": "header", "columns": ["src", "dst", "doc"]}
    values = [{"type": "string", "value": v} for v in ("passage:a", "passage:b", doc)]
    data = json.dumps(header) + "\n" + json.dumps({"type": "row", "values": values}) + "\n"
    endpoint.respond(200, text=data)
    path = tmp_path / "export.jsonl"
    path.write_text("previous")
    args = ["export", "--out", str(path)]
    assert CliRunner().invoke(app, args).exit_code == 1
    assert path.read_text() == "previous"
    endpoint.respond(200, text=data + json.dumps({"type": "summary", "has_more": False}))
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0
    request = endpoint.calls.last.request
    assert request.headers["accept"] == "application/x-ndjson"
    assert json.loads(request.content)["timeout_ms"] == 30000
    assert analytics.CITATIONS in json.loads(request.content)["query"]
    row = json.loads(path.read_text())
    assert row["from_pid"] == "a" and row["to_pid"] == "b" and row["citation"] == "Rule 1"


@pytest.mark.live
def test_live_reports_and_export(tmp_path):
    from contextlib import closing

    from niyam.graph.hydra import open_backend, stream_citations

    settings = Settings(NIYAM_CACHE_DIR=tmp_path)
    with closing(open_backend(settings)) as graph:
        ranking = analytics.most_cited(graph, settings)
        assert ranking.graph_bookmark and ranking.rules[0].citations == 68
        docs = analytics.document_citations(graph, settings)
        assert sum(d.citations for d in docs.documents) == 14134
    assert sum(1 for _ in stream_citations(settings)) == 14134


def test_database_selection_and_cache_isolation(tmp_path, monkeypatch):
    settings = Settings(NIYAM_CACHE_DIR=tmp_path)
    driver = MagicMock()
    session = driver.session.return_value.__enter__.return_value
    session.run.return_value.data.return_value = [{"sid": "passage:x", "n": 1}]
    monkeypatch.delenv("NIYAM_HYDRADB_DATABASE", raising=False)
    analytics.most_cited(HydraBackend(driver), settings)
    driver.session.assert_called_once_with()
    monkeypatch.setenv("NIYAM_HYDRADB_DATABASE", "customer-b")
    session.run.return_value.data.return_value = []
    assert analytics.most_cited(HydraBackend(driver), settings).rules == []
    driver.session.assert_called_with(database="customer-b")
    assert len(list(tmp_path.glob("*.json"))) == 2
    monkeypatch.setenv("NIYAM_HYDRADB_DATABASE", "../default")
    with pytest.raises(ValueError):
        HydraBackend(driver)


@pytest.mark.live
def test_explicit_default_database(monkeypatch):
    from contextlib import closing

    from niyam.graph.hydra import open_backend

    monkeypatch.setenv("NIYAM_HYDRADB_DATABASE", "default")
    with closing(open_backend()) as graph:
        assert (
            graph.out_edges(["05a7c46a-5ae7-46dc-9959-0022589fb3c0"])[0].citation
            == "GEN Rule 5.2.7"
        )
