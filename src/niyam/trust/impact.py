"""Change impact report for one rule.

After a rule is amended, a compliance team has to re-check every rule that cites
it, directly or through other rules, and every obligation stored on those rules.
This module puts that list together from what Niyam already stores:

- dependents: `GraphBackend.dependents(pid, hops)`, which is HydraDB's
  `algo.SSpaths` walk over incoming citation edges (up to 3 hops);
- the review of each citation edge on those paths: the decision traces written by
  `niyam.trust.review`;
- obligations: the `Obligation` entities written by `niyam.trust.obligations`;
- changes: the amendments recorded by `niyam.temporal.history.RuleHistory`.

Everything here reads. Nothing is written to any graph.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field

from niyam.graph.backend import GraphBackend, capture_reads
from niyam.trust.models import Obligation, ReviewStatus
from niyam.types import Passage, PathStep

QUOTE_CHARS = 1200
SUMMARY_CHARS = 200
NOTICE = "Generated from the ADGM corpus by Niyam. Not reviewed by a qualified person."

T = TypeVar("T")


class UnknownPassage(KeyError):
    """The pid is not in the corpus."""


class SourceUnavailable(RuntimeError):
    """One of the stores the report reads from failed."""

    def __init__(self, dependency: str, reason: str):
        super().__init__(f"{dependency} unavailable: {reason}")
        self.dependency = dependency
        self.reason = reason


# Records


class EdgeReview(BaseModel):
    """The latest review of one citation edge."""

    status: ReviewStatus
    reviewer: str
    at: datetime | None = None


class ImpactStep(PathStep):
    # None when no one has reviewed this edge.
    review: EdgeReview | None = None


class RuleRef(BaseModel):
    document: int | None = None
    passage_id: str = ""
    quote: str = ""


class ImpactDependent(BaseModel):
    pid: str
    document: int | None = None
    passage_id: str = ""
    hops: int
    # The words in this passage that cite the next passage on its path.
    citing_words: str = ""
    # Edges from this passage to the rule, in walking order.
    path: list[ImpactStep] = Field(default_factory=list)


class ImpactChange(BaseModel):
    date: datetime
    kind: Literal["added", "amended"]
    summary: str
    pid: str
    passage_id: str = ""
    version: int
    source: str = ""


class ImpactCounts(BaseModel):
    dependents: int = 0
    obligations: int = 0
    changes: int = 0


class ImpactReport(BaseModel):
    pid: str
    rule: RuleRef
    generated_at: datetime
    # The HydraDB bookmark of the dependents read. None for an in-memory graph.
    graph_bookmark: str | None = None
    hops: int
    # Changes are listed by effective date from this time. None: all recorded changes.
    since: datetime | None = None
    dependents: list[ImpactDependent] = Field(default_factory=list)
    obligations: list[Obligation] = Field(default_factory=list)
    changes: list[ImpactChange] = Field(default_factory=list)
    counts: ImpactCounts = Field(default_factory=ImpactCounts)
    markdown: str = ""


# Reading


def _read(dependency: str, call: Callable[[], T]) -> T:
    try:
        return call()
    except SourceUnavailable:
        raise
    except Exception as error:  # noqa: BLE001 - store down, timeout, driver error
        reason = str(error).strip() or type(error).__name__
        raise SourceUnavailable(dependency, reason) from error


def edge_reviews(trust_graph: Any) -> dict[str, EdgeReview]:
    """The latest review of every reviewed citation edge, by SelfGraph relation id.

    Reads the decision traces once. An edge counts as reviewed when it has a decision
    trace; a certification made outside `niyam.trust.review` is not reported.
    """
    from niyam.trust.review import _reviews

    found: dict[str, EdgeReview] = {}
    for relation, records in _reviews(trust_graph).items():
        last = records[-1]
        status: ReviewStatus = "approved" if last.decision == "approve" else "rejected"
        found[relation] = EdgeReview(status=status, reviewer=last.reviewer, at=last.at)
    return found


def stored_obligations(trust_graph: Any, pids: Iterable[str]) -> list[Obligation]:
    """Stored obligations of the given passages, in the order of `pids`.

    One `FROM_PASSAGE` lookup per passage. On the local HydraDB node that took about
    6 ms a passage, while reading every `Obligation` entity by type took 10 s.
    """
    from niyam.trust.obligations import stored

    return [ob for pid in dict.fromkeys(pids) for ob in stored(trust_graph, pid)]


def recorded_changes(
    history: Any, pids: Iterable[str], since: datetime | None
) -> list[ImpactChange]:
    """Amendments to the given passages whose effective date is on or after `since`.

    The corpus text that `RuleHistory` stores as version 1 when a rule is first
    amended is not a change, so it is left out.
    """
    from niyam.temporal.history import BASELINE_TIME, ORIGINAL_SOURCE

    wanted = set(pids)
    found = []
    for change in history.changes(since or BASELINE_TIME, by="effective").changes:
        if change.pid not in wanted:
            continue
        if change.version == 1 and change.source == ORIGINAL_SOURCE:
            continue
        text = " ".join(change.new_text.split())
        if len(text) > SUMMARY_CHARS:
            text = text[: SUMMARY_CHARS - 3].rstrip() + "..."
        verb = "Amended to" if change.kind == "amended" else "Recorded as"
        source = f" by {change.source}" if change.source else ""
        found.append(
            ImpactChange(
                date=change.effective_date,
                kind=change.kind,
                summary=f"{verb} version {change.version}{source}: {text}",
                pid=change.pid,
                passage_id=change.passage_id,
                version=change.version,
                source=change.source,
            )
        )
    return found


def build_report(
    pid: str,
    *,
    passages: Mapping[str, Passage],
    backend: GraphBackend,
    trust_graph: Any,
    history: Any,
    hops: int = 3,
    since: datetime | None = None,
    now: datetime | None = None,
    trust_lock: Any = None,
) -> ImpactReport:
    """The impact report of one rule. Raises `UnknownPassage` or `SourceUnavailable`."""
    from contextlib import nullcontext

    if not 1 <= hops <= 3:
        raise ValueError("Use 1 to 3 hops")
    passage = passages.get(pid)
    if passage is None:
        raise UnknownPassage(pid)
    lock = trust_lock or nullcontext()

    with capture_reads() as stamp:
        walked = _read("graph", lambda: backend.dependents(pid, hops))
    with lock:
        reviews = _read("trust graph", lambda: edge_reviews(trust_graph))

    from niyam.trust.review import citation_id

    dependents = []
    for rule in walked:
        cited = passages.get(rule.pid)
        steps = [
            ImpactStep(
                **step.model_dump(),
                review=reviews.get(citation_id(step.from_pid, step.to_pid)),
            )
            for step in rule.path
        ]
        dependents.append(
            ImpactDependent(
                pid=rule.pid,
                document=cited.document_id if cited else None,
                passage_id=cited.passage_id if cited else "",
                hops=rule.hops,
                citing_words=steps[0].evidence if steps else "",
                path=steps,
            )
        )

    pids = [pid, *(d.pid for d in dependents)]
    with lock:
        found = _read("trust graph", lambda: stored_obligations(trust_graph, pids))
    changes = _read("rule history", lambda: recorded_changes(history, pids, since))

    report = ImpactReport(
        pid=pid,
        rule=RuleRef(
            document=passage.document_id,
            passage_id=passage.passage_id,
            quote=passage.text[:QUOTE_CHARS],
        ),
        generated_at=now or datetime.now(UTC),
        graph_bookmark=stamp.bookmark,
        hops=hops,
        since=since,
        dependents=dependents,
        obligations=found,
        changes=changes,
        counts=ImpactCounts(
            dependents=len(dependents), obligations=len(found), changes=len(changes)
        ),
    )
    report.markdown = render_markdown(report)
    return report


# Markdown


def _cell(text: Any) -> str:
    value = " ".join(str(text if text is not None else "").split())
    return value.replace("|", "\\|") or "-"


def _rule_name(document: int | None, passage_id: str, pid: str) -> str:
    if document is None and not passage_id:
        return pid
    return f"Document {document}, passage {passage_id}"


def _review_text(review: EdgeReview | None) -> str:
    if review is None:
        return "not reviewed"
    return f"{review.status} by {review.reviewer}"


def render_markdown(report: ImpactReport) -> str:
    """A printable memo of the report."""
    rule = report.rule
    name = _rule_name(rule.document, rule.passage_id, report.pid)
    since = report.since.date().isoformat() if report.since else "the first recorded change"
    lines = [
        f"# Change impact report: {name}",
        "",
        f"- Rule pid: `{report.pid}`",
        f"- Generated: {report.generated_at.isoformat(timespec='seconds')}",
        f"- Citation hops followed: {report.hops}",
        f"- Changes listed from: {since}",
        f"- Graph bookmark: `{report.graph_bookmark or 'none'}`",
        "",
        "## Rule text",
        "",
    ]
    lines += [f"> {line}" if line else ">" for line in rule.quote.splitlines()] or ["> -"]
    lines += [
        "",
        f"## Rules that depend on this rule ({report.counts.dependents})",
        "",
    ]
    if report.dependents:
        lines += [
            "| Rule | Hops | Citing words | Path (passages) | Review of each edge |",
            "|---|---|---|---|---|",
        ]
        # Every passage on a path is itself a dependent, or the rule.
        names = {dep.pid: dep.passage_id or dep.pid for dep in report.dependents}
        names[report.pid] = rule.passage_id or report.pid
        for dep in report.dependents:
            hops = [*(step.from_pid for step in dep.path), report.pid]
            path = " -> ".join(names.get(pid, pid) for pid in hops)
            reviews = "; ".join(_review_text(step.review) for step in dep.path)
            lines.append(
                f"| {_cell(_rule_name(dep.document, dep.passage_id, dep.pid))} | {dep.hops} "
                f"| {_cell(dep.citing_words)} | {_cell(path)} | {_cell(reviews)} |"
            )
    else:
        lines.append(f"No rule cites this rule within {report.hops} hops.")
    lines += ["", f"## Obligations to re-check ({report.counts.obligations})", ""]
    if report.obligations:
        lines += [
            "| Rule | Actor | Modality | Action | Condition | Deadline |",
            "|---|---|---|---|---|---|",
        ]
        for ob in report.obligations:
            lines.append(
                f"| {_cell(_rule_name(ob.document_id, ob.passage_id, ob.pid))} "
                f"| {_cell(ob.actor)} | {_cell(ob.modality)} | {_cell(ob.action)} "
                f"| {_cell(ob.condition)} | {_cell(ob.deadline)} |"
            )
    else:
        lines.append("No obligations are stored for this rule or its dependents.")
    lines += ["", f"## Recorded changes ({report.counts.changes})", ""]
    if report.changes:
        lines += ["| Effective date | Rule | Kind | Summary |", "|---|---|---|---|"]
        for change in report.changes:
            lines.append(
                f"| {change.date.date().isoformat()} "
                f"| {_cell(change.passage_id or change.pid)} | {change.kind} "
                f"| {_cell(change.summary)} |"
            )
    else:
        lines.append("No amendments are recorded for this rule or its dependents.")
    lines += ["", "---", "", NOTICE, ""]
    return "\n".join(lines)
