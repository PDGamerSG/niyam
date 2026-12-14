"""Applicability register: does a rule apply to the firm, who said so, why and when.

Each assessment is a SelfGraph decision trace in the regulation graph:

- steps: the passage's `PART_OF` relation (every passage has exactly one), then the
  obligation's `FROM_PASSAGE` relation when the assessment is about one obligation.
  A decision step has to be a stored relation, and these are the relations that
  start or end at the passage.
- actor: the `Reviewer` entity of the person who assessed it.
- summary: the verdict, one of "applies", "does_not_apply" or "partly".
- rationale: why.
- event_time: when it was made.
- status: "active" for the current assessment of a rule, "completed" once a later
  assessment of the same rule supersedes it, "reversed" once it is withdrawn.

A new assessment does not delete the old one. It marks it "completed" and names it
in its own title ("...; supersedes <id>"), so the chain can be read back from the
graph. Withdrawing an assessment marks it "reversed" and writes a second decision
trace (summary "withdrawn") with the same steps, the person who withdrew it and the
reason. Nothing is deleted.

Stale flag. An assessment is stale when the rule changed after it was made. Two
checks are used:

- the rule history (`niyam.temporal.history.RuleHistory`): an amendment, version 2
  or later, recorded after the assessment was made. Amendments are stored there,
  in their own namespace, so this is the check that fires in practice;
- the check behind SelfGraph's `stale_decision_step` lint: a step relation of the
  decision is no longer current, for example because a graph rebuild retired it.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from selfgraph.ids import relation_id

from niyam.graph.aliases import ALIASES
from niyam.trust.review import reviewer_id
from niyam.types import Passage

Verdict = Literal["applies", "does_not_apply", "partly"]
AssessmentStatus = Literal["active", "completed", "reversed"]
VERDICTS: tuple[str, ...] = ("applies", "does_not_apply", "partly")
WITHDRAWN = "withdrawn"
PART_OF = "PART_OF"
FROM_PASSAGE = "FROM_PASSAGE"
ASSESSMENT_PREFIX = "decision:applicability-"
WITHDRAWAL_PREFIX = "decision:applicability-withdrawal-"
PAGE = 500
_SUPERSEDES = re.compile(r"; supersedes (\S+)$")
_WITHDRAWS = re.compile(r"^Withdrew applicability assessment (\S+) ")


class UnknownPassage(KeyError):
    """The passage is not in the regulation graph."""


class NoActiveAssessment(KeyError):
    """The rule has no active assessment to withdraw."""


# Records


class Assessment(BaseModel):
    id: str
    pid: str
    verdict: Verdict
    reviewer: str
    rationale: str = ""
    obligation_id: str | None = None
    status: AssessmentStatus
    # True when the rule changed after the assessment was made. See `stale_reason`.
    stale: bool = False
    stale_reason: str | None = None
    made_at: datetime
    # The assessment that replaced this one, when status is "completed".
    superseded_by: str | None = None
    # The assessment this one replaced.
    supersedes: str | None = None
    withdrawn_by: str | None = None
    withdrawn_reason: str | None = None
    withdrawn_at: datetime | None = None
    # The rulebook short name, such as "COBS", from `niyam.graph.aliases`.
    document: str | None = None
    document_id: int | None = None
    passage_id: str = ""


class AssessmentHistory(BaseModel):
    current: Assessment | None = None
    # Every assessment of the rule, oldest first.
    history: list[Assessment] = Field(default_factory=list)


class RegisterCounts(BaseModel):
    applies: int = 0
    does_not_apply: int = 0
    partly: int = 0
    stale: int = 0


class Register(BaseModel):
    counts: RegisterCounts = Field(default_factory=RegisterCounts)
    items: list[Assessment] = Field(default_factory=list)


class AssessRequest(BaseModel):
    verdict: Verdict
    reviewer: str = Field(min_length=1, max_length=200)
    rationale: str = Field(min_length=1, max_length=4000)
    obligation_id: str | None = Field(default=None, max_length=300)


class WithdrawRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=4000)


# Helpers


def _now() -> datetime:
    return datetime.now(UTC)


def _part_of(graph: Any, pid: str) -> Any:
    """The passage's PART_OF relation, the step every assessment points at."""
    page = graph.relations.list(from_entity="passage:" + pid, type=PART_OF, limit=1)
    if not page.items:
        raise UnknownPassage(pid)
    return page.items[0]


def _obligation_step(graph: Any, pid: str, obligation_id: str) -> str:
    rid = relation_id(obligation_id, FROM_PASSAGE, "passage:" + pid)
    if graph.relations.get(rid) is None:
        raise ValueError(f"obligation {obligation_id!r} is not stored for passage {pid!r}")
    return rid


def _ensure_reviewer(graph: Any, name: str) -> str:
    actor = reviewer_id(name)
    graph.insert.facts({"entities": [{"id": actor, "type": "Reviewer", "name": name}]})
    return actor


def _made_at(trace: Any) -> datetime:
    return trace.event_time or trace.created_at


def _order(trace: Any) -> tuple[datetime, datetime, str]:
    return (_made_at(trace), trace.created_at, trace.id)


def _trace_pid(trace: Any) -> str | None:
    if not trace.steps:
        return None
    first = min(trace.steps, key=lambda s: s.order)
    return first.from_entity.removeprefix("passage:")


def _trace_obligation(trace: Any) -> str | None:
    for step in trace.steps:
        if step.to_entity.startswith("passage:") and not step.from_entity.startswith("passage:"):
            return step.from_entity
    return None


def _is_assessment(trace: Any) -> bool:
    return trace.id.startswith(ASSESSMENT_PREFIX) and not trace.id.startswith(WITHDRAWAL_PREFIX)


def _is_withdrawal(trace: Any) -> bool:
    return trace.id.startswith(WITHDRAWAL_PREFIX)


class _Names:
    """Reviewer names by actor entity id, read once each."""

    def __init__(self, graph: Any):
        self._graph = graph
        self._names: dict[str, str] = {}

    def __call__(self, actor: str | None) -> str:
        actor = actor or ""
        if actor not in self._names:
            entity = self._graph.entities.get(actor) if actor else None
            self._names[actor] = entity.name if entity else actor.removeprefix("reviewer:")
        return self._names[actor]


_BY_NAME = {name.casefold(): doc for doc, names in ALIASES.items() for name in names}


def document_name(document_id: int | None) -> str | None:
    """The rulebook short name, as the centrality route gives it."""
    if document_id is None:
        return None
    names = ALIASES.get(document_id)
    return names[0] if names else f"Document {document_id}"


def document_id(document: int | str) -> int:
    """A document id from a number, a short name ("COBS") or a full name, any case."""
    if isinstance(document, int):
        return document
    text = document.strip()
    if text.isdigit():
        return int(text)
    if text.casefold().startswith("document ") and text[9:].strip().isdigit():
        return int(text[9:].strip())
    if text.casefold() in _BY_NAME:
        return _BY_NAME[text.casefold()]
    raise ValueError(f"unknown document {document!r}; give a number or a name such as COBS")


def _rule_info(
    graph: Any, pid: str, passages: Mapping[str, Passage] | None
) -> tuple[int | None, str]:
    passage = (passages or {}).get(pid)
    if passage is not None:
        return passage.document_id, passage.passage_id
    entity = graph.entities.get("passage:" + pid)
    if entity is None:
        return None, ""
    props = entity.properties
    return props.get("document_id"), str(props.get("passage_id", ""))


def _amendments(history: Any, pid: str) -> list[Any]:
    """Recorded amendments of a rule (version 2 or later). Empty without a history."""
    if history is None:
        return []
    try:
        versions = history.history(pid)
    except KeyError:
        return []
    return [v for v in versions if v.recorded and v.version > 1 and v.recorded_at is not None]


def _stale(
    graph: Any, trace: Any, amendments: list[Any], current_steps: dict[str, bool]
) -> str | None:
    made = _made_at(trace)
    later = [v for v in amendments if v.recorded_at > made]
    if later:
        latest = max(later, key=lambda v: v.recorded_at)
        source = f" ({latest.source})" if latest.source else ""
        return (
            f"rule amended after this assessment: version {latest.version}{source}, "
            f"recorded {latest.recorded_at.isoformat(timespec='seconds')}"
        )
    for step in trace.steps:
        rid = step.relation_id
        if rid not in current_steps:
            rel = graph.relations.get(rid)
            current_steps[rid] = rel is not None and rel.invalidated_at is None
        if not current_steps[rid]:
            return f"step relation {rid} is no longer current"
    return None


def _to_assessment(
    graph: Any,
    trace: Any,
    *,
    names: _Names,
    amendments: list[Any],
    current_steps: dict[str, bool],
    rule: tuple[int | None, str],
    superseded_by: str | None = None,
    withdrawal: Any | None = None,
) -> Assessment:
    reason = _stale(graph, trace, amendments, current_steps)
    match = _SUPERSEDES.search(trace.title)
    return Assessment(
        id=trace.id,
        pid=_trace_pid(trace) or "",
        verdict=trace.summary,
        reviewer=names(trace.actor_entity),
        rationale=trace.rationale or "",
        obligation_id=_trace_obligation(trace),
        status=trace.status,
        stale=reason is not None,
        stale_reason=reason,
        made_at=_made_at(trace),
        superseded_by=superseded_by if trace.status == "completed" else None,
        supersedes=match.group(1) if match else None,
        withdrawn_by=names(withdrawal.actor_entity) if withdrawal else None,
        withdrawn_reason=(withdrawal.rationale or "") if withdrawal else None,
        withdrawn_at=_made_at(withdrawal) if withdrawal else None,
        document=document_name(rule[0]),
        document_id=rule[0],
        passage_id=rule[1],
    )


def _traces(graph: Any, pid: str) -> tuple[list[Any], dict[str, Any]]:
    """Assessments of one rule, oldest first, and withdrawals by assessment id."""
    assessments: list[Any] = []
    withdrawals: dict[str, Any] = {}
    for trace in graph.decisions.iterate(limit=PAGE):
        if not trace.id.startswith(ASSESSMENT_PREFIX) or _trace_pid(trace) != pid:
            continue
        if _is_withdrawal(trace):
            match = _WITHDRAWS.search(trace.title)
            if match:
                withdrawals[match.group(1)] = trace
        else:
            assessments.append(trace)
    assessments.sort(key=_order)
    return assessments, withdrawals


# Public functions


def history(
    graph: Any,
    pid: str,
    rule_history: Any | None = None,
    passages: Mapping[str, Passage] | None = None,
) -> AssessmentHistory:
    """Every assessment of a rule, oldest first, and the active one."""
    traces, withdrawals = _traces(graph, pid)
    names = _Names(graph)
    amendments = _amendments(rule_history, pid)
    rule = _rule_info(graph, pid, passages)
    current_steps: dict[str, bool] = {}
    superseded_by: dict[str, str] = {}
    for trace in traces:
        match = _SUPERSEDES.search(trace.title)
        if match:
            superseded_by[match.group(1)] = trace.id
    items = [
        _to_assessment(
            graph,
            trace,
            names=names,
            amendments=amendments,
            current_steps=current_steps,
            rule=rule,
            superseded_by=superseded_by.get(trace.id),
            withdrawal=withdrawals.get(trace.id),
        )
        for trace in traces
    ]
    current = next((a for a in reversed(items) if a.status == "active"), None)
    return AssessmentHistory(current=current, history=items)


def current(
    graph: Any,
    pid: str,
    rule_history: Any | None = None,
    passages: Mapping[str, Passage] | None = None,
) -> Assessment | None:
    return history(graph, pid, rule_history, passages).current


def assess(
    graph: Any,
    pid: str,
    verdict: str,
    reviewer: str,
    rationale: str,
    obligation_id: str | None = None,
    *,
    rule_history: Any | None = None,
    passages: Mapping[str, Passage] | None = None,
) -> Assessment:
    """Record whether a rule applies. The rule's active assessment, if any, is
    marked "completed" and named as superseded by the new one."""
    if verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
    reviewer = reviewer.strip()
    rationale = rationale.strip()
    if not reviewer:
        raise ValueError("reviewer is empty")
    if not rationale:
        raise ValueError("rationale is empty")
    steps = [_part_of(graph, pid).id]
    obligation_id = (obligation_id or "").strip() or None
    if obligation_id:
        steps.append(_obligation_step(graph, pid, obligation_id))
    actor = _ensure_reviewer(graph, reviewer)
    active = _active(graph, pid)
    title = f"Applicability of passage {pid}: {verdict}"
    if active:
        title += f"; supersedes {max(active, key=_order).id}"
    new_id = f"{ASSESSMENT_PREFIX}{uuid.uuid4().hex}"
    graph.decisions.create(
        title,
        id=new_id,
        steps=steps,
        actor_entity=actor,
        summary=verdict,
        rationale=rationale,
        status="active",
        event_time=_now(),
    )
    for old in active:
        graph.decisions.update(old.id, status="completed")
    found = history(graph, pid, rule_history, passages)
    return next(a for a in found.history if a.id == new_id)


def _all_active(graph: Any) -> list[Any]:
    """Every active decision, read with the store's status filter."""
    return list(graph.decisions.iterate(status="active", limit=PAGE))


def _active(graph: Any, pid: str) -> list[Any]:
    return [t for t in _all_active(graph) if _is_assessment(t) and _trace_pid(t) == pid]


def withdraw(
    graph: Any,
    pid: str,
    reviewer: str,
    reason: str,
    *,
    rule_history: Any | None = None,
    passages: Mapping[str, Passage] | None = None,
) -> Assessment:
    """Withdraw the active assessment of a rule. It is marked "reversed" and the
    withdrawal is stored as its own decision trace, so nothing is lost."""
    reviewer = reviewer.strip()
    reason = reason.strip()
    if not reviewer:
        raise ValueError("reviewer is empty")
    if not reason:
        raise ValueError("reason is empty")
    active = _active(graph, pid)
    if not active:
        raise NoActiveAssessment(pid)
    target = max(active, key=_order)
    actor = _ensure_reviewer(graph, reviewer)
    graph.decisions.create(
        f"Withdrew applicability assessment {target.id} of passage {pid}",
        id=f"{WITHDRAWAL_PREFIX}{uuid.uuid4().hex}",
        steps=[s.relation_id for s in sorted(target.steps, key=lambda s: s.order)],
        actor_entity=actor,
        summary=WITHDRAWN,
        rationale=reason,
        status="completed",
        event_time=_now(),
    )
    for trace in active:
        graph.decisions.update(trace.id, status="reversed")
    found = history(graph, pid, rule_history, passages)
    return next(a for a in found.history if a.id == target.id)


def register(
    graph: Any,
    verdict: str | None = None,
    reviewer: str | None = None,
    document: int | str | None = None,
    *,
    rule_history: Any | None = None,
    passages: Mapping[str, Passage] | None = None,
) -> Register:
    """The active assessment of every assessed rule, by document and passage.

    `reviewer` matches part of the name, in any case. `document` is a document id or
    a rulebook name such as "COBS". Counts are over the listed items.
    """
    if verdict is not None and verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
    wanted_doc = None if document is None or document == "" else document_id(document)
    wanted = (reviewer or "").strip().lower()
    latest: dict[str, Any] = {}
    for trace in _all_active(graph):
        if not _is_assessment(trace):
            continue
        pid = _trace_pid(trace)
        if pid and (pid not in latest or _order(trace) > _order(latest[pid])):
            latest[pid] = trace
    names = _Names(graph)
    current_steps: dict[str, bool] = {}
    items: list[Assessment] = []
    for pid, trace in latest.items():
        if verdict and trace.summary != verdict:
            continue
        if wanted and wanted not in names(trace.actor_entity).lower():
            continue
        rule = _rule_info(graph, pid, passages)
        if wanted_doc is not None and rule[0] != wanted_doc:
            continue
        items.append(
            _to_assessment(
                graph,
                trace,
                names=names,
                amendments=_amendments(rule_history, pid),
                current_steps=current_steps,
                rule=rule,
            )
        )
    items.sort(
        key=lambda a: (a.document_id if a.document_id is not None else -1, a.passage_id, a.pid)
    )
    counts = RegisterCounts()
    for item in items:
        setattr(counts, item.verdict, getattr(counts, item.verdict) + 1)
        counts.stale += item.stale
    return Register(counts=counts, items=items)


# Export

COLUMNS = (
    "document",
    "passage_id",
    "pid",
    "verdict",
    "reviewer",
    "made_at",
    "stale",
    "rationale",
    "obligation_id",
    "id",
)


def _row(item: Assessment) -> list[str]:
    values = {
        "document": item.document or "",
        "passage_id": item.passage_id,
        "pid": item.pid,
        "verdict": item.verdict,
        "reviewer": item.reviewer,
        "made_at": item.made_at.isoformat(timespec="seconds"),
        "stale": "yes" if item.stale else "no",
        "rationale": item.rationale,
        "obligation_id": item.obligation_id or "",
        "id": item.id,
    }
    return [values[c] for c in COLUMNS]


def to_csv(items: Iterable[Assessment]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for item in items:
        writer.writerow(_row(item))
    return out.getvalue()


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def to_markdown(reg: Register) -> str:
    c = reg.counts
    lines = [
        "# Applicability register",
        "",
        f"Generated {_now().isoformat(timespec='seconds')}. "
        f"Applies: {c.applies}. Does not apply: {c.does_not_apply}. Partly: {c.partly}. "
        f"Stale: {c.stale}.",
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "|" + "---|" * len(COLUMNS),
    ]
    for item in reg.items:
        lines.append("| " + " | ".join(_cell(v) for v in _row(item)) + " |")
    return "\n".join(lines) + "\n"
