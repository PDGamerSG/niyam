from typer.testing import CliRunner

from niyam.graph.cli import app


def test_wait_reports_backend_error_without_traceback(monkeypatch):
    def unavailable(**kwargs):
        raise RuntimeError("Run make hydradb")

    monkeypatch.setattr("niyam.graph.hydra.open_backend", unavailable)
    result = CliRunner().invoke(app, ["wait", "--timeout", "0"])
    assert result.exit_code == 1
    assert "make hydradb" in result.output
    assert "Traceback" not in result.output


def test_build_rejects_a_read_only_scope(monkeypatch):
    from unittest.mock import AsyncMock

    load = AsyncMock()
    monkeypatch.setattr("niyam.graph.build.build", load)
    monkeypatch.setenv("NIYAM_HYDRADB_DATABASE", "customer-b")
    result = CliRunner().invoke(app, ["build"])
    assert result.exit_code == 2
    assert "selects reads only" in result.output
    load.assert_not_called()
