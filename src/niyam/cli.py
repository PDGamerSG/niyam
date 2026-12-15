"""Command line entry point. Each package owns its own sub-command group."""

from __future__ import annotations

import importlib

import typer

app = typer.Typer(help="Niyam: compliance answers that follow the cross-references.")

# name -> module that exposes a typer app called `app`
_GROUPS = {
    "data": "niyam.data.cli",
    "graph": "niyam.graph.cli",
    "index": "niyam.retrieve.cli",
    "eval": "niyam.eval.cli",
    "trust": "niyam.trust.cli",
    "demo": "niyam.demo.cli",
}

for _name, _module in _GROUPS.items():
    try:
        app.add_typer(importlib.import_module(_module).app, name=_name)
    except ModuleNotFoundError as error:  # a group that is not built yet
        if not _module.startswith(error.name or "\0"):
            raise



@app.command()
def ask(
    question: str = typer.Argument(..., help="The compliance question."),
    language: str = typer.Option("auto", help="auto, en, hi, ta, bn and so on."),
    retriever: str = typer.Option("graph", help="graph, graph_hybrid, hybrid, vector or bm25."),
    k: int = typer.Option(10, help="Number of passages given to the model."),
):
    """Answer one question and print the rules used and the citation path between them."""
    from rich.console import Console

    from niyam.api.app import ask as answer_question
    from niyam.api.deps import get_services
    from niyam.api.schemas import AskRequest

    console = Console()
    services = get_services()
    response = answer_question(
        AskRequest(question=question, language=language, retriever=retriever, k=k), services
    )
    by_pid = {c.pid: c for c in response.cited}

    def label(pid: str) -> str:
        cited = by_pid.get(pid) or services.passages().get(pid)
        if cited is None:
            return pid
        return f"document {cited.document_id}, {cited.passage_id}"

    console.print(response.answer, markup=False, highlight=False)
    console.print()
    console.print("Rules used", style="bold")
    for number, cited in enumerate(response.cited, start=1):
        found = "found by search" if cited.origin == "seed" else f"reached by {cited.origin}"
        console.print(f"  {number}. {label(cited.pid)}  ({found})", markup=False, highlight=False)
    if response.paths:
        console.print()
        console.print("Citation path", style="bold")
        for step in response.paths:
            evidence = " ".join(step.evidence.split())
            if len(evidence) > 90:
                evidence = evidence[:90].rstrip() + "..."
            via = f'  via "{evidence}"' if evidence else ""
            console.print(
                f"  {label(step.from_pid)}  -[{step.relation}]->  {label(step.to_pid)}{via}",
                markup=False,
                highlight=False,
            )
    console.print()
    note = f"  degraded: {'; '.join(response.degraded_reasons)}" if response.degraded else ""
    console.print(
        f"retriever {response.retriever_used}, {response.latency_ms:.0f} ms, "
        f"${response.usage.cost_usd:.5f}{note}",
        style="dim",
        markup=False,
        highlight=False,
    )


if __name__ == "__main__":
    app()
