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
}

for _name, _module in _GROUPS.items():
    try:
        app.add_typer(importlib.import_module(_module).app, name=_name)
    except ModuleNotFoundError as error:  # a group that is not built yet
        if error.name != _module:
            raise

if __name__ == "__main__":
    app()
