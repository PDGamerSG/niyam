"""Report routes: the change impact report of one rule, as JSON or a Markdown memo,
and the review checklist of conditions for a set of rules.

`niyam.api.app` includes `router` when this module exists. The routes only read.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse

from niyam.api.deps import DependencyUnavailable, Services, get_services
from niyam.trust import conditions, impact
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


@router.get("/conditions", response_model=conditions.Conditions)
def get_conditions(
    services: ServicesDep,
    trust: TrustDep,
    pid: Annotated[list[str], Query(min_length=1)],
    obligations: bool = True,
) -> conditions.Conditions:
    """Conditions and exceptions quoted from the given rules (1 to 10 pids) and from the
    rules one citation away from them, for a reviewer to check.

    A text search for six phrases such as "subject to" and "does not apply". Each item
    is an exact slice of the source text with its offsets. When the graph cannot be
    read, only the given rules are checked and `warnings` says so. With `obligations`,
    obligations already stored for the given rules are added; none are extracted."""
    pids = list(dict.fromkeys(p.strip() for p in pid if p.strip()))
    if not 1 <= len(pids) <= conditions.MAX_PIDS:
        detail = f"give 1 to {conditions.MAX_PIDS} distinct pids, got {len(pids)}"
        raise HTTPException(status_code=422, detail=detail)
    passages = services.passages()
    unknown = [p for p in pids if p not in passages]
    if unknown:
        raise HTTPException(status_code=404, detail=f"unknown passage {unknown[0]!r}")
    return conditions.build(
        pids,
        passages=passages,
        backend=services.backend,
        trust_graph=trust.graph if obligations else None,
        trust_lock=trust.lock,
    )
