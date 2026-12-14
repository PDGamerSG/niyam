"""Trust routes: citation evidence and review, answer checks, the obligation register
and audit replay. `niyam.api.app` includes `router` when this module exists.

The routes read the corpus and rule history through `Services` and use their own
`TrustService` (regulation graph and LLM client, opened on first use).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query

from niyam.api.deps import DependencyUnavailable, Services, get_services
from niyam.temporal.models import Replay, TimelineEntry
from niyam.trust import citation_check, obligations, review
from niyam.trust.models import (
    AnswerCheckRequest,
    CitationRecord,
    Modality,
    ObligationList,
    ReviewQueue,
    ReviewRequest,
)
from niyam.trust.readiness import load_saved
from niyam.trust.service import TrustService, get_trust
from niyam.types import Passage

router = APIRouter(tags=["trust"])

ServicesDep = Annotated[Services, Depends(get_services)]
TrustDep = Annotated[TrustService, Depends(get_trust)]
T = TypeVar("T")


def _unavailable(dependency: str, error: Exception) -> DependencyUnavailable:
    if isinstance(error, DependencyUnavailable):
        return error
    return DependencyUnavailable(dependency, str(error).strip() or type(error).__name__)


def _graph_call(trust: TrustService, call: Callable[[Any], T]) -> T:
    """Run one call on the regulation graph, turning failures into 404, 422 or 503."""
    from selfgraph.errors import ValidationError

    try:
        graph = trust.graph()
    except Exception as error:  # noqa: BLE001 - store missing or unreachable
        raise _unavailable("trust graph", error) from error
    try:
        with trust.lock:
            return call(graph)
    except review.UnknownCitation as error:
        raise HTTPException(status_code=404, detail=f"no citation edge {error.args[0]}") from error
    except (ValueError, ValidationError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001
        raise _unavailable("trust graph", error) from error


def _passage(services: Services, pid: str) -> Passage:
    passage = services.passage(pid)
    if passage is None:
        raise HTTPException(status_code=404, detail=f"unknown passage {pid!r}")
    return passage


# Reviewed citations


@router.get("/citations/review-queue", response_model=ReviewQueue)
def get_review_queue(
    services: ServicesDep, trust: TrustDep, limit: Annotated[int, Query(ge=1, le=500)] = 20
) -> ReviewQueue:
    """Uncertain citation edges no one has reviewed, lowest resolver confidence first."""

    def call(graph: Any) -> ReviewQueue:
        candidates = trust.cached_candidates()
        if candidates is None:
            # Recomputed from the corpus text in about a second. Paging through
            # every stored relation instead took two minutes on the full graph.
            candidates = review.uncertain_edges_from_text(services.passages().values())
            trust.cache_candidates(candidates)
        return review.review_queue(graph, limit=limit, candidates=candidates)

    return _graph_call(trust, call)


@router.get("/citations/{from_pid}/{to_pid}", response_model=CitationRecord)
def get_citation(from_pid: str, to_pid: str, trust: TrustDep) -> CitationRecord:
    """The citation edge, its evidence records and its review status."""
    return _graph_call(trust, lambda g: review.citation(g, from_pid, to_pid))


@router.post("/citations/{from_pid}/{to_pid}/review", response_model=CitationRecord)
def post_review(
    from_pid: str, to_pid: str, request: ReviewRequest, trust: TrustDep
) -> CitationRecord:
    """Approve (certify) or reject a citation edge and record who decided and why."""
    record = _graph_call(
        trust,
        lambda g: review.review(
            g, from_pid, to_pid, request.reviewer, request.decision, request.note
        ),
    )
    trust.forget_candidates()
    return record


# Answer checks


@router.post("/answers/check", response_model=citation_check.AnswerCheck)
def post_answer_check(
    request: AnswerCheckRequest, services: ServicesDep
) -> citation_check.AnswerCheck:
    """Check an answer's [Pn] tags and figures against the passages it cites.

    `cited[i].n` is the number the answer uses for that passage; by default it is the
    passage's place in the list, starting at 1.
    """
    numbered: dict[int, Passage] = {}
    for place, ref in enumerate(request.cited, start=1):
        numbered[ref.n or place] = _passage(services, ref.pid)
    return citation_check.check_answer(request.answer, numbered)


# Obligation register


@router.post("/passages/{pid}/obligations", response_model=ObligationList)
def post_obligations(
    pid: str, services: ServicesDep, trust: TrustDep, refresh: bool = False
) -> ObligationList:
    """Extract and store the obligations of one passage. Returns the stored ones if
    there are any, unless `refresh` is set."""
    passage = _passage(services, pid)
    try:
        llm = trust.llm()
    except Exception as error:  # noqa: BLE001 - no backend configured
        raise _unavailable("LLM", error) from error
    model = services.settings.answer_model

    def call(graph: Any) -> ObligationList:
        try:
            return obligations.extract_and_store(graph, passage, llm, model, refresh=refresh)
        except Exception as error:
            from niyam.answer.llm import LLMError

            if isinstance(error, LLMError):
                raise _unavailable("LLM", error) from error
            raise

    return _graph_call(trust, call)


@router.get("/passages/{pid}/obligations", response_model=ObligationList)
def get_passage_obligations(pid: str, services: ServicesDep, trust: TrustDep) -> ObligationList:
    """The obligations stored for one passage. Nothing is extracted."""
    _passage(services, pid)
    found = _graph_call(trust, lambda g: obligations.stored(g, pid))
    return ObligationList(pid=pid, obligations=found, stored=bool(found))


@router.get("/obligations", response_model=ObligationList)
def get_obligations(
    trust: TrustDep,
    actor: str | None = None,
    modality: Modality | None = None,
    document_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 50,
) -> ObligationList:
    """The obligation register, filtered by actor (part of the name), modality and document."""
    found = _graph_call(
        trust,
        lambda g: obligations.register(
            g, actor=actor, modality=modality, document_id=document_id, limit=limit
        ),
    )
    return ObligationList(obligations=found, stored=True)


# Audit replay


def _history_call(services: Services, call: Callable[[Any], T]) -> T:
    from niyam.temporal.history import UnknownRule

    try:
        history = services.history()
        return call(history)
    except UnknownRule as error:
        raise HTTPException(status_code=404, detail=f"unknown passage {error.args[0]!r}") from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:  # noqa: BLE001 - store down or unreachable
        raise _unavailable("rule history", error) from error


@router.get("/passages/{pid}/replay", response_model=Replay)
def get_replay(
    pid: str, services: ServicesDep, effective: datetime, known_at: datetime | None = None
) -> Replay:
    """The text of a rule in force on `effective`, as the graph knew it at `known_at`
    (default: now). Dates without a time mean midnight UTC."""
    _passage(services, pid)
    known = known_at or datetime.now(UTC)
    return _history_call(services, lambda h: h.replay(pid, effective, known))


@router.get("/passages/{pid}/timeline", response_model=list[TimelineEntry])
def get_timeline(pid: str, services: ServicesDep) -> list[TimelineEntry]:
    """Every change the graph recorded about a rule, oldest first."""
    _passage(services, pid)
    return _history_call(services, lambda h: h.timeline(pid))


# Build quality report


@router.get("/trust/readiness")
def get_readiness(services: ServicesDep) -> dict[str, Any]:
    """The readiness lint saved by the last graph build. It is not run on request,
    because it reads the whole namespace."""
    report = load_saved(services.settings.results_dir)
    if report is None:
        raise HTTPException(
            status_code=404,
            detail="no readiness report saved; run `niyam graph build` or "
            "`niyam trust readiness --refresh`",
        )
    return report
