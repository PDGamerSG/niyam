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
