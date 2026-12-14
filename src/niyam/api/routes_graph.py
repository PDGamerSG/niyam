"""Directed citation walks and counts."""

from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from niyam.api.deps import DependencyUnavailable, Services, get_services
from niyam.api.schemas import CitationPaths
from niyam.graph import analytics
from niyam.temporal.models import ImpactedRule

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


@contextmanager
def _graph(services: Services, *pids: str):
    for pid in pids:
        if services.passage(pid) is None:
            raise HTTPException(status_code=404, detail=f"unknown passage {pid!r}")
    backend = services.backend()
    if not pids and not hasattr(backend, "query"):
        raise DependencyUnavailable("graph", "citation counts require HydraDB")
    try:
        yield backend
    except (RuntimeError, OSError, ValueError) as exc:
        raise DependencyUnavailable("graph", str(exc)) from exc


@router.get("/paths")
def citation_paths(
    services: ServicesDep,
    from_pid: Annotated[str, Query(alias="from")],
    to_pid: Annotated[str, Query(alias="to")],
    max_hops: Annotated[int, Query(ge=1, le=4)] = 4,
    limit: Annotated[int, Query(ge=1, le=10)] = 3,
) -> CitationPaths:
    """Follow current citations from one passage to another."""
    with _graph(services, from_pid, to_pid) as backend:
        paths = backend.citation_paths(from_pid, to_pid, max_hops, limit)
    return CitationPaths(paths=paths, message=None if paths else f"no path within {max_hops} hops")


@router.get("/passages/{pid}/dependents")
def dependents(
    pid: str, services: ServicesDep, hops: Annotated[int, Query(ge=1, le=3)] = 3
) -> list[ImpactedRule]:
    """Show the path from each dependent passage to this one."""
    with _graph(services, pid) as backend:
        rules = backend.dependents(pid, hops)
    results = []
    for rule in rules:
        passage = services.passage(rule.pid)
        results.append(
            ImpactedRule(
                pid=rule.pid,
                hops=rule.hops,
                path=rule.path,
                document_id=passage.document_id if passage else None,
                passage_id=passage.passage_id if passage else "",
                text=passage.text if passage else "",
            )
        )
    return results


@router.get("/rules/most-cited")
def most_cited(
    services: ServicesDep, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> analytics.Ranking:
    with _graph(services) as backend:
        return analytics.most_cited(backend, services.settings, limit)


@router.get("/documents/citations")
def document_citations(services: ServicesDep) -> analytics.DocumentCitations:
    with _graph(services) as backend:
        return analytics.document_citations(backend, services.settings)
