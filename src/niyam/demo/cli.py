"""Demo data commands.

    niyam demo seed            write the labelled demo records to the HydraDB node
    niyam demo seed --local D  write them to embedded Kuzu graphs in folder D
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from niyam.config import get_settings

app = typer.Typer(no_args_is_help=True, help="Labelled demo records for the hosted service.")


@app.command()
def seed(
    local: Annotated[
        Path | None,
        typer.Option(help="Use embedded Kuzu graphs in this folder instead of HydraDB."),
    ] = None,
    file: Annotated[
        Path | None, typer.Option(help="Seed records to use instead of the packaged seed.json.")
    ] = None,
    quiet: bool = typer.Option(False, help="Print only the summary."),
):
    """Write the fictional, labelled demo records that are not stored yet.

    Applicability assessments, citation reviews, obligations, simulated amendments
    and a watchlist. A second run writes nothing.
    """
    from niyam.data import load_corpus
    from niyam.demo.seed import load
    from niyam.demo.seed import seed as run
    from niyam.temporal.history import RuleHistory
    from niyam.trust.service import open_graph

    settings = get_settings()
    passages = {p.pid: p for p in load_corpus(settings.corpus_dir)}
    if local is not None:
        local.mkdir(parents=True, exist_ok=True)
        graph = open_graph(settings, local / "graph.kuzu")
        history = RuleHistory.local(local / "rules.kuzu", passages=passages)
    else:
        graph = open_graph(settings, "hydradb")
        history = RuleHistory.from_settings(settings, passages=passages)
    try:
        report = run(
            graph,
            history,
            passages,
            load(str(file) if file else None),
            log=(lambda _: None) if quiet else typer.echo,
        )
    finally:
        history.close()
        if hasattr(graph, "close"):
            graph.close()
    typer.echo("Demo seed summary")
    for line in report.lines():
        typer.echo(f"  {line}")
    typer.echo(f"  total written: {report.total_written}")
