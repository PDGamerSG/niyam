"""Keystone and bridge rules from the saved HydraDB centrality snapshot.

The snapshot is computed offline by `niyam graph centrality` on a scratch HydraDB node
and ships inside the package, so this route needs no database.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from niyam.graph import centrality

router = APIRouter()


class CentralRule(BaseModel):
    rank: int
    pid: str
    document: str
    passage_id: str
    pagerank: float | None
    betweenness: float | None
    in_degree: int | None


class Centrality(BaseModel):
    computed_at: str | None
    hydradb_version: str | None
    gds_version: str | None
    method: str
    source_bookmark: str | None
    timings_ms: dict[str, float]
    measure: str
    rules: list[CentralRule]


def _snapshot() -> dict:
    """NIYAM_CENTRALITY_FILE overrides the packaged snapshot."""
    override = os.getenv("NIYAM_CENTRALITY_FILE")
    try:
        return centrality.load_snapshot(Path(override) if override else None)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(
            status_code=404,
            detail="No centrality snapshot. Run 'niyam graph centrality' on a scratch node.",
        ) from exc


@router.get("/rules/centrality")
def rule_centrality(
    measure: Literal["pagerank", "betweenness", "in_degree"] = "pagerank",
    limit: Annotated[int, Query(ge=1, le=centrality.TOP)] = 20,
) -> Centrality:
    """Keystone rules (PageRank), bridge rules (betweenness) or most cited (in-degree)."""
    snapshot = _snapshot()
    try:
        rules = centrality.ranked(snapshot, measure, limit)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Centrality(
        computed_at=snapshot.get("computed_at"),
        hydradb_version=snapshot.get("hydradb_version"),
        gds_version=snapshot.get("gds_version"),
        method=snapshot.get("method", ""),
        source_bookmark=snapshot.get("source_bookmark"),
        timings_ms=snapshot.get("timings_ms", {}),
        measure=measure,
        rules=rules,
    )
