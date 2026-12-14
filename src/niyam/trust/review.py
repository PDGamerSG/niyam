"""Human review of citation edges.

An analyst approves or rejects one REFERS_TO edge. Both are recorded with
SelfGraph:

- approve: `relations.certify(id, by=reviewer)` marks the edge as verified. A
  certified edge is kept when a later write would retire it, and `retrieve` puts it
  first among equally close facts.
- reject: removes the mark with `relations.uncertify(id)` if there was one. The
  edge itself stays, so retrieval and the published benchmark do not change.
- both: `decisions.create(...)` stores a decision trace whose step is the edge,
  whose actor is the reviewer and whose rationale is the note. That is the trail of
  who decided what and why.

All functions take a `SyncSelfGraph` over the regulation namespace.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from typing import Any

from selfgraph.ids import relation_id

from niyam.trust.models import (
    CertificationMark,
    CitationRecord,
    EvidenceRecord,
    QueueItem,
    ReviewQueue,
    ReviewRecord,
)

REFERS_TO = "REFERS_TO"
PAGE = 500


class UnknownCitation(KeyError):
    """No current citation edge between the two passages."""


def citation_id(from_pid: str, to_pid: str) -> str:
    """The SelfGraph id of the citation edge from one passage to another."""
    return relation_id("passage:" + from_pid, REFERS_TO, "passage:" + to_pid)


def reviewer_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return "reviewer:" + (slug or "unnamed")


def _pid(entity_id: str) -> str:
    return entity_id.removeprefix("passage:")


def _relation(graph: Any, from_pid: str, to_pid: str) -> Any:
    rel = graph.relations.get(citation_id(from_pid, to_pid))
    if rel is None:
        raise UnknownCitation(f"{from_pid}->{to_pid}")
    return rel


def _reviews(graph: Any, rid: str | None = None) -> dict[str, list[ReviewRecord]]:
    """Review decisions by relation id, oldest first."""
    found: dict[str, list[ReviewRecord]] = {}
    names: dict[str, str] = {}
    for trace in graph.decisions.iterate(limit=PAGE):
        if trace.summary not in ("approve", "reject"):
            continue
        for step in trace.steps:
            if rid is not None and step.relation_id != rid:
                continue
            actor = trace.actor_entity or ""
            if actor not in names:
                entity = graph.entities.get(actor) if actor else None
                names[actor] = entity.name if entity else actor.removeprefix("reviewer:")
            found.setdefault(step.relation_id, []).append(
                ReviewRecord(
                    decision_id=trace.id,
                    reviewer=names[actor],
                    decision=trace.summary,
                    note=trace.rationale or "",
                    at=trace.event_time or trace.created_at,
                )
            )
    for items in found.values():
        items.sort(key=lambda r: (r.at, r.decision_id))
    return found


def _status(reviews: list[ReviewRecord]) -> str:
    if not reviews:
        return "unreviewed"
    return "approved" if reviews[-1].decision == "approve" else "rejected"


def evidence(graph: Any, from_pid: str, to_pid: str) -> list[EvidenceRecord]:
    """The evidence records SelfGraph holds for one citation edge."""
    rel = _relation(graph, from_pid, to_pid)
    page = graph.relations.evidence(rel.id, limit=50)
    return [EvidenceRecord(**ev.model_dump(exclude={"chunk_id"})) for ev in page.items]


def citation(graph: Any, from_pid: str, to_pid: str) -> CitationRecord:
    """The edge, its evidence and its review status."""
    rel = _relation(graph, from_pid, to_pid)
    reviews = _reviews(graph, rel.id).get(rel.id, [])
    props = rel.properties
    return CitationRecord(
        from_pid=_pid(rel.from_entity),
        to_pid=_pid(rel.to_entity),
        relation_id=rel.id,
        citation=str(props.get("citation", "")),
        context=str(props.get("evidence", "")),
        resolver=str(props.get("resolver", "")),
        confidence=props.get("confidence"),
        evidence=evidence(graph, from_pid, to_pid),
        status=_status(reviews),
        certified_by=rel.certified_by,
        certified_at=rel.certified_at,
        certifications=[CertificationMark(**c.model_dump()) for c in rel.certifications],
        reviews=reviews,
    )


def review(
    graph: Any, from_pid: str, to_pid: str, reviewer: str, decision: str, note: str = ""
) -> CitationRecord:
    """Approve or reject one citation edge and record the decision."""
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be 'approve' or 'reject'")
    if not reviewer.strip():
        raise ValueError("reviewer is empty")
    rel = _relation(graph, from_pid, to_pid)
    actor = reviewer_id(reviewer)
    graph.insert.facts(
        {"entities": [{"id": actor, "type": "Reviewer", "name": reviewer.strip()}]}
    )
    if decision == "approve":
        graph.relations.certify(rel.id, by=reviewer.strip())
    elif rel.certified_by:
        graph.relations.uncertify(rel.id)
    verb = "Approved" if decision == "approve" else "Rejected"
    graph.decisions.create(
        f"{verb} citation {from_pid} -> {to_pid}",
        id=f"decision:review-{rel.id.split(':', 1)[1]}-{uuid.uuid4().hex[:12]}",
        steps=[rel.id],
        actor_entity=actor,
        summary=decision,
        rationale=note.strip() or None,
        status="completed",
    )
    return citation(graph, from_pid, to_pid)


def uncertain_edges(graph: Any, below: float = 1.0) -> list[QueueItem]:
    """Current citation edges under `below` resolver confidence and not certified,
    lowest confidence first."""
    items = []
    for rel in graph.relations.iterate(type=REFERS_TO, limit=PAGE):
        confidence = rel.properties.get("confidence")
        if confidence is None or float(confidence) >= below or rel.certified_by:
            continue
        items.append(
            QueueItem(
                from_pid=_pid(rel.from_entity),
                to_pid=_pid(rel.to_entity),
                relation_id=rel.id,
                citation=str(rel.properties.get("citation", "")),
                context=str(rel.properties.get("evidence", "")),
                resolver=str(rel.properties.get("resolver", "")),
                confidence=float(confidence),
            )
        )
    items.sort(key=lambda q: (q.confidence, q.from_pid, q.to_pid))
    return items


def uncertain_edges_from_text(passages: Iterable[Any], below: float = 1.0) -> list[QueueItem]:
    """The same list as `uncertain_edges`, computed from the corpus text.

    The graph is built by running the citation resolver over every passage, and a
    relation's id is derived from its two ends. So the uncertain edges and their ids
    can be recomputed from the text in about a second, instead of paging through
    every stored relation, which takes minutes on a large graph. Reviews are still
    read from the graph, so an edge someone has decided on leaves the queue.
    """
    from niyam.graph.citations import Resolver

    passages = list(passages)
    resolver = Resolver(passages)
    items = []
    for passage in passages:
        edges, _, _ = resolver.resolve(passage)
        for edge in edges:
            if edge.confidence >= below:
                continue
            items.append(
                QueueItem(
                    from_pid=edge.from_pid,
                    to_pid=edge.to_pid,
                    relation_id=citation_id(edge.from_pid, edge.to_pid),
                    citation=edge.citation,
                    context=edge.evidence,
                    resolver=edge.resolver,
                    confidence=float(edge.confidence),
                )
            )
    items.sort(key=lambda q: (q.confidence, q.from_pid, q.to_pid))
    return items


def review_queue(
    graph: Any, limit: int = 20, candidates: list[QueueItem] | None = None
) -> ReviewQueue:
    """Uncertain edges no one has reviewed, lowest resolver confidence first."""
    if candidates is None:
        candidates = uncertain_edges(graph)
    reviewed = _reviews(graph)
    open_items = [q for q in candidates if q.relation_id not in reviewed]
    return ReviewQueue(pending=len(open_items), items=open_items[: max(0, limit)])
