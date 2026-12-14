"""Applicability register and watchlist routes. `niyam.api.app` includes `router` when this module
exists.

Assessments are SelfGraph decision traces in the regulation graph (see
`niyam.trust.applicability`). The POST and DELETE routes write, so the access control in
`niyam.api.security` asks for the API key when `NIYAM_API_KEY` is set. The stale
flag reads the rule history; when it cannot be opened the flag only covers retired
step relations and the response says `amendments_checked: false`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from niyam.api.deps import Services, get_services
from niyam.api.routes_trust import _graph_call, _passage
from niyam.trust import applicability, watchlist
from niyam.trust.applicability import (
    Assessment,
    AssessmentHistory,
    AssessRequest,
    Register,
    Verdict,
    WithdrawRequest,
)
from niyam.trust.service import TrustService, get_trust
from niyam.trust.watchlist import Watch, Watchlist, WatchRequest

router = APIRouter(tags=["applicability"])

ServicesDep = Annotated[Services, Depends(get_services)]
TrustDep = Annotated[TrustService, Depends(get_trust)]
T = TypeVar("T")


class HistoryResponse(AssessmentHistory):
    # False when the rule history could not be read, so amendments were not checked.
    amendments_checked: bool = True


class RegisterResponse(Register):
    amendments_checked: bool = True


def _rule_history(services: Services) -> Any | None:
    try:
        return services.history()
    except Exception:  # noqa: BLE001 - the register still works without it
        return None


def _passages(services: Services) -> dict[str, Any] | None:
    try:
        return services.passages()
    except Exception:  # noqa: BLE001
        return None


def _call(trust: TrustService, call: Callable[[Any], T]) -> T:
    def guarded(graph: Any) -> T:
        try:
            return call(graph)
        except applicability.UnknownPassage as error:
            raise HTTPException(
                status_code=404, detail=f"passage {error.args[0]!r} is not in the graph"
            ) from error
        except applicability.NoActiveAssessment as error:
            raise HTTPException(
                status_code=404, detail=f"no active assessment for passage {error.args[0]!r}"
            ) from error
        except watchlist.NotWatched as error:
            raise HTTPException(
                status_code=404, detail=f"passage {error.args[0]!r} is not on the watchlist"
            ) from error

    return _graph_call(trust, guarded)


@router.post("/passages/{pid}/applicability", response_model=Assessment)
def post_applicability(
    pid: str, request: AssessRequest, services: ServicesDep, trust: TrustDep
) -> Assessment:
    """Record whether a rule applies to the firm. A later assessment supersedes the
    earlier one, which is kept with status "completed"."""
    _passage(services, pid)
    history = _rule_history(services)
    return _call(
        trust,
        lambda g: applicability.assess(
            g,
            pid,
            request.verdict,
            request.reviewer,
            request.rationale,
            request.obligation_id,
            rule_history=history,
            passages=_passages(services),
        ),
    )


@router.get("/passages/{pid}/applicability", response_model=HistoryResponse)
def get_applicability(pid: str, services: ServicesDep, trust: TrustDep) -> HistoryResponse:
    """The active assessment of a rule and every assessment of it, oldest first."""
    _passage(services, pid)
    history = _rule_history(services)
    found = _call(
        trust,
        lambda g: applicability.history(g, pid, history, _passages(services)),
    )
    return HistoryResponse(**found.model_dump(), amendments_checked=history is not None)


@router.post("/passages/{pid}/applicability/withdraw", response_model=Assessment)
def post_withdraw(
    pid: str, request: WithdrawRequest, services: ServicesDep, trust: TrustDep
) -> Assessment:
    """Withdraw the active assessment. It is kept with status "reversed", and who
    withdrew it and why are stored as a decision trace of their own."""
    _passage(services, pid)
    history = _rule_history(services)
    return _call(
        trust,
        lambda g: applicability.withdraw(
            g,
            pid,
            request.reviewer,
            request.reason,
            rule_history=history,
            passages=_passages(services),
        ),
    )


def _register(
    services: Services,
    trust: TrustService,
    verdict: str | None,
    reviewer: str | None,
    document: str | None,
) -> RegisterResponse:
    history = _rule_history(services)
    found = _call(
        trust,
        lambda g: applicability.register(
            g,
            verdict=verdict,
            reviewer=reviewer,
            document=document,
            rule_history=history,
            passages=_passages(services),
        ),
    )
    return RegisterResponse(**found.model_dump(), amendments_checked=history is not None)


@router.get("/applicability", response_model=RegisterResponse)
def get_register(
    services: ServicesDep,
    trust: TrustDep,
    verdict: Verdict | None = None,
    reviewer: str | None = None,
    document: str | None = None,
) -> RegisterResponse:
    """The active assessment of every assessed rule, with counts by verdict.
    `reviewer` matches part of the name. `document` is a rulebook name such as COBS,
    or a document id."""
    return _register(services, trust, verdict, reviewer, document)


@router.get("/applicability/export")
def export_register(
    services: ServicesDep,
    trust: TrustDep,
    format: Annotated[Literal["csv", "markdown"], Query()] = "csv",
    verdict: Verdict | None = None,
    reviewer: str | None = None,
    document: str | None = None,
) -> Response:
    """The register as a CSV or Markdown file."""
    found = _register(services, trust, verdict, reviewer, document)
    if format == "csv":
        body, media, name = applicability.to_csv(found.items), "text/csv", "applicability.csv"
    else:
        body, media, name = applicability.to_markdown(found), "text/markdown", "applicability.md"
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


# Watchlist


@router.post("/watchlist/{pid}", response_model=Watch)
def post_watch(pid: str, request: WatchRequest, services: ServicesDep, trust: TrustDep) -> Watch:
    """Put a rule on a reviewer's watchlist."""
    _passage(services, pid)
    return _call(trust, lambda g: watchlist.watch(g, pid, request.reviewer))


@router.delete("/watchlist/{pid}", response_model=Watch)
def delete_watch(
    pid: str,
    services: ServicesDep,
    trust: TrustDep,
    reviewer: Annotated[str, Query(min_length=1, max_length=200)],
) -> Watch:
    """Take a rule off a reviewer's watchlist. The record is kept as a new version."""
    _passage(services, pid)
    return _call(trust, lambda g: watchlist.unwatch(g, pid, reviewer))


def _backend(services: Services) -> Any | None:
    try:
        return services.backend()
    except Exception:  # noqa: BLE001 - the list still shows the watched rules
        return None


@router.get("/watchlist", response_model=Watchlist)
def get_watchlist(
    services: ServicesDep,
    trust: TrustDep,
    reviewer: str | None = None,
    since: datetime | None = None,
    by: Literal["recorded", "effective"] = "recorded",
    hops: Annotated[int, Query(ge=1, le=watchlist.MAX_HOPS)] = watchlist.MAX_HOPS,
) -> Watchlist:
    """Watched rules, with the amendments to them and to the rules that cite them
    (up to `hops`) since `since`, or since each rule was put on the list."""
    history = _rule_history(services)
    backend = _backend(services)
    passages = _passages(services)
    return _call(
        trust,
        lambda g: watchlist.watchlist(
            g,
            reviewer,
            since=since,
            by=by,
            hops=hops,
            rule_history=history,
            backend=backend,
            passages=passages,
        ),
    )
