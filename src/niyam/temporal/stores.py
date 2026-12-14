"""SelfGraph stores for rule history.

`local_store` is an embedded store with no server, for tests and the demo. It uses
SelfGraph's `SQLiteStore` when the installed release has it, and its embedded
`KuzuStore` otherwise (selfgraph 0.3.0, the current release, has no SQLiteStore).
`hydradb_store` connects to the HydraDB node named in the settings.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from niyam.config import Settings, get_settings


@dataclass
class LocalStore:
    """An embedded store and the temporary folder to delete when it is closed."""

    store: Any
    kind: str
    _tmpdir: str | None = field(default=None, repr=False)

    def cleanup(self) -> None:
        if self._tmpdir:
            shutil.rmtree(self._tmpdir, ignore_errors=True)
            self._tmpdir = None


def local_store(path: str | Path | None = None) -> LocalStore:
    """An embedded store. With no path the graph lives in a temporary folder."""
    try:
        from selfgraph import SQLiteStore  # type: ignore[attr-defined]
    except ImportError:
        SQLiteStore = None  # noqa: N806

    if SQLiteStore is not None:
        return LocalStore(SQLiteStore(str(path) if path else ":memory:"), "sqlite")

    from selfgraph import KuzuStore

    tmpdir = None
    if path is None:
        tmpdir = tempfile.mkdtemp(prefix="niyam-rules-")
        path = Path(tmpdir) / "rules.kuzu"
    return LocalStore(KuzuStore(str(path)), "kuzu", tmpdir)


def hydradb_store(settings: Settings | None = None) -> Any:
    """A store on the HydraDB node from the settings. Connects on first use."""
    from selfgraph import HydraDBStore

    settings = settings or get_settings()
    return HydraDBStore(
        settings.hydradb_uri, auth=(settings.hydradb_user, settings.hydradb_token)
    )
