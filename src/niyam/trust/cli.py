"""Trust commands: readiness report, citation review and the obligation register.

They use the HydraDB node from the settings, or an embedded Kuzu graph with
`--local PATH` (or NIYAM_TRUST_STORE=PATH). Review and obligation commands write to
the graph they use.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from niyam.config import get_settings

app = typer.Typer(no_args_is_help=True, help="Evidence, review and obligations on the graph.")


@app.callback()
def main(
    ctx: typer.Context,
    local: Annotated[
        Path | None,
        typer.Option(help="Use an embedded Kuzu graph in this folder instead of HydraDB."),
    ] = None,
):
    from niyam.trust.service import TrustService

    ctx.obj = TrustService(get_settings(), local=local)


def _graph(ctx: typer.Context):
    try:
        return ctx.obj.graph()
    except Exception as exc:  # noqa: BLE001
        typer.echo(f"Could not open the graph: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command()
def readiness(
    ctx: typer.Context,
    refresh: bool = typer.Option(False, help="Run the lint now. It reads the whole namespace."),
    save: bool = typer.Option(False, help="With --refresh, save it in results/graph_stats.json."),
    as_json: bool = typer.Option(False, "--json", help="Print the report as JSON."),
):
    """Print the build quality report (SelfGraph's readiness lint)."""
    from niyam.trust.readiness import describe, load_saved, summarize
    from niyam.trust.readiness import save as save_report

    settings = get_settings()
    if refresh:
        report = summarize(_graph(ctx).readiness())
        if save:
            typer.echo(f"saved to {save_report(settings.results_dir, report)}", err=True)
    else:
        report = load_saved(settings.results_dir)
        if report is None:
            typer.echo(
                "No readiness report saved. Run `niyam graph build` or use --refresh.", err=True
            )
            raise typer.Exit(1)
    if as_json:
        typer.echo(json.dumps(report, indent=2))
    else:
        typer.echo("\n".join(describe(report)))


@app.command()
def queue(ctx: typer.Context, limit: int = typer.Option(20, min=1)):
    """List uncertain citation edges no one has reviewed, lowest confidence first."""
    from niyam.trust.review import review_queue

    result = review_queue(_graph(ctx), limit=limit)
    typer.echo(f"{result.pending} citation edges wait for review")
    for item in result.items:
        context = " ".join(item.context.split())
        typer.echo(
            f"{item.confidence:.2f}  {item.from_pid} -> {item.to_pid}  "
            f"{item.citation!r}  ({item.resolver})\n      {context}"
        )


@app.command()
def citation(ctx: typer.Context, from_pid: str, to_pid: str):
    """Show a citation edge with its evidence and review status."""
    from niyam.trust.review import UnknownCitation
    from niyam.trust.review import citation as read

    try:
        record = read(_graph(ctx), from_pid, to_pid)
    except UnknownCitation as exc:
        typer.echo(f"No citation edge {from_pid} -> {to_pid}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(record.model_dump_json(indent=2))


@app.command()
def review(
    ctx: typer.Context,
    from_pid: str,
    to_pid: str,
    approve: bool = typer.Option(..., "--approve/--reject", help="Approve or reject the edge."),
    by: str = typer.Option(..., "--by", help="Reviewer name."),
    note: str = typer.Option("", help="Why."),
):
    """Approve (certify) or reject a citation edge, recorded as a SelfGraph decision."""
    from niyam.trust.review import UnknownCitation
    from niyam.trust.review import review as record_review

    try:
        record = record_review(
            _graph(ctx), from_pid, to_pid, by, "approve" if approve else "reject", note
        )
    except UnknownCitation as exc:
        typer.echo(f"No citation edge {from_pid} -> {to_pid}", err=True)
        raise typer.Exit(1) from exc
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    last = record.reviews[-1]
    typer.echo(
        f"{record.status}: {from_pid} -> {to_pid} by {last.reviewer} "
        f"(decision {last.decision_id})"
    )


@app.command()
def obligations(
    ctx: typer.Context,
    pid: str,
    refresh: bool = typer.Option(False, help="Extract again even if some are stored."),
):
    """Extract, store and print the obligations of one passage."""
    from niyam.data import load_corpus
    from niyam.trust.obligations import extract_and_store

    settings = get_settings()
    passage = next((p for p in load_corpus(settings.corpus_dir) if p.pid == pid), None)
    if passage is None:
        typer.echo(f"Unknown passage {pid}", err=True)
        raise typer.Exit(1)
    result = extract_and_store(
        _graph(ctx), passage, ctx.obj.llm(), settings.answer_model, refresh=refresh
    )
    typer.echo(result.model_dump_json(indent=2))
