"""Evaluate a split or render a completed summary."""

from pathlib import Path

import typer

from niyam.config import get_settings
from niyam.eval import general as general_runner
from niyam.eval import runner

app = typer.Typer(
    help="Run and report the ObliQA-XRef, ObliQA and ObliQA-MP benchmarks.", no_args_is_help=True
)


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


@app.command()
def general(
    dataset: str = typer.Option(..., help="obliqa, obliqa-mp or obliqa-xref"),
    split: str = typer.Option("dev", help="dev or test. Tune on dev only."),
    limit: int | None = typer.Option(None, min=1),
    tag: str | None = typer.Option(None, help="Default: general-<dataset>-<split>"),
    retrievers: str = ",".join(general_runner.DEFAULT_RETRIEVERS),
    strict: bool = False,
):
    """Retrieval-only run on ObliQA, ObliQA-MP or ObliQA-XRef (variable gold passages)."""
    names = tuple(name.strip() for name in retrievers.split(","))
    try:
        summary = general_runner.run(dataset, split, limit, tag, names, strict)
    except Exception as exc:
        typer.echo(f"Evaluation failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    k = summary["k"]
    mapping = summary["mapping"]
    typer.echo(
        f"{dataset} {split}: {summary['count']} questions "
        f"({mapping['questions_unmapped']} unmapped and left out)"
    )
    for name, pipeline in summary["pipelines"].items():
        scores = pipeline["metrics"]
        typer.echo(
            f"{name}: AllGold@{k} {scores[f'AllGold@{k}']:.4f}, "
            f"Recall@{k} {scores[f'Recall@{k}']:.4f}, MAP@10 {scores['MAP@10']:.4f}, "
            f"walked {scores['walked']:.2f}, p50 {scores['retrieval_ms_p50']:.1f} ms"
        )
    typer.echo(get_settings().results_dir / (summary["tag"] + ".json"))


@app.command("general-report")
def general_report(
    tags: str = typer.Option(
        ",".join(f"general-{name}-test" for name in ("obliqa-xref", "obliqa", "obliqa-mp")),
        help="Comma-separated summary tags, one per dataset.",
    ),
    output: Path = Path("docs/BENCHMARK-GENERAL.md"),
):
    """Write the side-by-side report for the retrieval-only runs."""
    from niyam.eval.general_report import write_general_report

    root = get_settings().results_dir
    paths = [root / f"{tag.strip()}.json" for tag in tags.split(",") if tag.strip()]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise typer.BadParameter("Missing summaries: " + ", ".join(missing))
    write_general_report(paths, output)
    typer.echo(f"Wrote {output} from {len(paths)} summaries")
