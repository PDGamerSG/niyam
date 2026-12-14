"""Evaluate a split or render a completed summary."""

from pathlib import Path

import typer

from niyam.config import get_settings
from niyam.eval import runner

app = typer.Typer(help="Run and report the ObliQA-XRef benchmark.", no_args_is_help=True)


@app.command()
def run(
    split: str = "test",
    limit: int | None = typer.Option(None, min=1),
    tag: str | None = None,
    retrievers: str = ",".join(runner.DEFAULT_RETRIEVERS),
    no_answers: bool = typer.Option(False, "--no-answers"),
    strict: bool = False,
):
    """Run or resume a split. Use a fresh tag after changing prompts or retrieval code."""
    names = tuple(name.strip() for name in retrievers.split(","))
    try:
        summary = runner.run(split, limit, tag, names, no_answers, strict)
    except Exception as exc:
        typer.echo(f"Evaluation failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    k = summary["k"]
    typer.echo(f"{summary['count']} questions, {summary['passages']} passages")
    for name, pipeline in summary["pipelines"].items():
        scores = pipeline["metrics"]
        typer.echo(
            f"{name}: Both@{k} {scores[f'Both@{k}']:.6f}, Recall@{k} {scores[f'Recall@{k}']:.6f}"
        )
    typer.echo(get_settings().results_dir / (summary["tag"] + ".json"))


@app.command()
def report(tag: str | None = None, output: Path = Path("docs/BENCHMARK.md")):
    """Write Markdown from a named summary or the most recent run."""
    from niyam.eval.report import write_report

    root = get_settings().results_dir
    path = (
        root / f"{tag}.json"
        if tag
        else max(root.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, default=None)
    )
    if not path or not path.is_file():
        raise typer.BadParameter("No matching summary. Run niyam eval run first.")
    write_report(path, output)
    typer.echo(f"Wrote {output} from {path}")
