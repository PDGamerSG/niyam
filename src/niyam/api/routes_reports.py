"""Report routes: the change impact report of one rule, as JSON or a Markdown memo.

`niyam.api.app` includes `router` when this module exists. The routes only read.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse

from niyam.api.deps import DependencyUnavailable, Services, get_services
from niyam.trust import impact
from niyam.trust.service import TrustService, get_trust

router = APIRouter(tags=["reports"])

ServicesDep = Annotated[Services, Depends(get_services)]
TrustDep = Annotated[TrustService, Depends(get_trust)]


def _filename(passage_id: str, pid: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", passage_id or pid).strip("-.")
    return f"impact-{name or 'rule'}.md"


@router.get(
    "/passages/{pid}/impact-report",
    response_model=impact.ImpactReport,
    responses={200: {"content": {"text/markdown": {}}}},
)
def get_impact_report(
    pid: str,
    services: ServicesDep,
    trust: TrustDep,
    hops: Annotated[int, Query(ge=1, le=3)] = 3,
    since: str | None = None,
    output: Annotated[Literal["json", "markdown"], Query(alias="format")] = "json",
):
    """Rules that cite this rule within `hops`, the review of each citation edge, the
    obligations stored on all of them and the amendments recorded since `since` (an ISO
    date, by effective date). `format=markdown` returns a printable memo."""
    from niyam.temporal.history import to_utc

    try:
        start = to_utc(since) if since else None
    except ValueError as error:
        detail = f"since must be an ISO date: {error}"
        raise HTTPException(status_code=422, detail=detail) from error
    passage = services.passage(pid)
    if passage is None:
        raise HTTPException(status_code=404, detail=f"unknown passage {pid!r}")

    backend = services.backend()
    history = services.history()
    try:
        graph = trust.graph()
    except Exception as error:  # noqa: BLE001 - store missing or unreachable
        if isinstance(error, DependencyUnavailable):
            raise
        raise DependencyUnavailable("trust graph", str(error) or type(error).__name__) from error

    try:
        report = impact.build_report(
            pid,
            passages=services.passages(),
            backend=backend,
            trust_graph=graph,
            history=history,
            hops=hops,
            since=start,
            trust_lock=trust.lock,
        )
    except impact.UnknownPassage as error:
        raise HTTPException(status_code=404, detail=f"unknown passage {pid!r}") from error
    except impact.SourceUnavailable as error:
        raise DependencyUnavailable(error.dependency, error.reason) from error

    if output == "markdown":
        name = _filename(passage.passage_id, pid)
        return PlainTextResponse(
            report.markdown,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )
    return report
