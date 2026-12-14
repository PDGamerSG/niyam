"""Watchlist: a reviewer watches rules and sees what changed in them and in the
rules that cite them.

Storage is SelfGraph preferences in the regulation graph, one per reviewer and rule:

    subject_entity: the Reviewer entity     key: "watches"
    value_entity:   the Passage entity      stance: "preference"
    properties:     {"pid", "watching", "watched_at", "removed_at"}

The id is SelfGraph's derived preference id, so watching a rule twice finds the
same record. Removing a rule from the list does not delete the preference. It
writes a new version with `watching: false` (`preferences.update`), so
`preferences.versions` keeps the full record of when a rule was watched.

Changes come from the rule history (`RuleHistory.changes`). Dependents come from
`GraphBackend.dependents(pid, hops)`, the HydraDB walk over incoming citation edges.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from selfgraph.ids import preference_id

from niyam.temporal.history import to_utc
from niyam.temporal.models import Change
from niyam.trust.applicability import UnknownPassage, document_name
from niyam.trust.review import reviewer_id
from niyam.types import Passage

KEY = "watches"
STANCE = "preference"
PAGE = 500
MAX_HOPS = 2


class NotWatched(KeyError):
    """The reviewer does not watch this rule."""


class WatchRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=200)


class Watch(BaseModel):
    pid: str
    reviewer: str
    watching: bool
    watched_at: datetime | None = None
    removed_at: datetime | None = None
    preference_id: str


class ChangedDependent(BaseModel):
    pid: str
    document: str | None = None
    document_id: int | None = None
    passage_id: str = ""
    hops: int
    changes: list[Change] = Field(default_factory=list)


class WatchedRule(BaseModel):
    pid: str
    document: str | None = None
    document_id: int | None = None
    passage_id: str = ""
    reviewer: str
    watched_at: datetime | None = None
    # Changes are listed from this time: the `since` asked for, else `watched_at`.
    since: datetime
    changes: list[Change] = Field(default_factory=list)
    # How many rules cite this one within `hops`, and those of them that changed.
    dependents: int = 0
    changed_dependents: list[ChangedDependent] = Field(default_factory=list)


class Watchlist(BaseModel):
    by: Literal["recorded", "effective"] = "recorded"
    hops: int = MAX_HOPS
    # False when the citation graph could not be read, so dependents were not listed.
    dependents_checked: bool = True
    # False when the rule history could not be read, so no changes were listed.
    changes_checked: bool = True
    items: list[WatchedRule] = Field(default_factory=list)


def _now() -> datetime:
    return datetime.now(UTC)


def _ids(reviewer: str, pid: str) -> tuple[str, str, str]:
    subject = reviewer_id(reviewer)
    value = "passage:" + pid
    return subject, value, preference_id(subject, STANCE, KEY, value)


def _time(value: Any) -> datetime | None:
    return to_utc(str(value)) if value else None


def _watch(pref: Any, name: str) -> Watch:
    props = pref.properties
    return Watch(
        pid=str(props.get("pid", pref.value_entity.removeprefix("passage:"))),
        reviewer=name,
        watching=bool(props.get("watching", True)),
        watched_at=_time(props.get("watched_at")),
        removed_at=_time(props.get("removed_at")),
        preference_id=pref.id,
    )


def watch(graph: Any, pid: str, reviewer: str) -> Watch:
    """Add a rule to a reviewer's watchlist. Watching it again changes nothing."""
    reviewer = reviewer.strip()
    if not reviewer:
        raise ValueError("reviewer is empty")
    if graph.entities.get("passage:" + pid) is None:
        raise UnknownPassage(pid)
    subject, value, pref_id = _ids(reviewer, pid)
    graph.insert.facts({"entities": [{"id": subject, "type": "Reviewer", "name": reviewer}]})
    existing = graph.preferences.get(pref_id)
    stamp = _now().isoformat()
    if existing is None:
        pref = graph.preferences.create(
            subject,
            KEY,
            value,
            stance=STANCE,
            properties={"pid": pid, "watching": True, "watched_at": stamp},
            event_time=stamp,
        )
    elif not existing.properties.get("watching", True):
        pref = graph.preferences.update(
            pref_id,
            properties={"watching": True, "watched_at": stamp},
            remove_properties=["removed_at"],
            event_time=stamp,
        )
    else:
        pref = existing
    return _watch(pref, reviewer)


def unwatch(graph: Any, pid: str, reviewer: str) -> Watch:
    """Take a rule off a reviewer's watchlist. The preference keeps its history."""
    reviewer = reviewer.strip()
    if not reviewer:
        raise ValueError("reviewer is empty")
    _, _, pref_id = _ids(reviewer, pid)
    existing = graph.preferences.get(pref_id)
    if existing is None or not existing.properties.get("watching", True):
        raise NotWatched(pid)
    stamp = _now().isoformat()
    pref = graph.preferences.update(
        pref_id, properties={"watching": False, "removed_at": stamp}, event_time=stamp
    )
    return _watch(pref, reviewer)


def watches(graph: Any, reviewer: str | None = None) -> list[Watch]:
    """Rules being watched, by one reviewer or by everyone, oldest first."""
    subject = reviewer_id(reviewer) if reviewer and reviewer.strip() else None
    names: dict[str, str] = {}
    found = []
    for pref in graph.preferences.iterate(subject, key=KEY, stance=STANCE, limit=PAGE):
        if not pref.is_current or not pref.properties.get("watching", True):
            continue
        if pref.subject_entity not in names:
            entity = graph.entities.get(pref.subject_entity)
            names[pref.subject_entity] = (
                entity.name if entity else pref.subject_entity.removeprefix("reviewer:")
            )
        found.append(_watch(pref, names[pref.subject_entity]))
    found.sort(key=lambda w: (w.watched_at or datetime.min.replace(tzinfo=UTC), w.pid))
    return found


def _rule(pid: str, passages: Mapping[str, Passage]) -> tuple[str | None, int | None, str]:
    passage = passages.get(pid)
    if passage is None:
        return None, None, ""
    return document_name(passage.document_id), passage.document_id, passage.passage_id


def watchlist(
    graph: Any,
    reviewer: str | None = None,
    *,
    since: datetime | None = None,
    by: Literal["recorded", "effective"] = "recorded",
    hops: int = MAX_HOPS,
    rule_history: Any | None = None,
    backend: Any | None = None,
    passages: Mapping[str, Passage] | None = None,
) -> Watchlist:
    """Watched rules with what changed in them and in their dependents.

    Changes are read from `since`, or from when each rule was put on the list.
    `by="recorded"` lists amendments stored in the window; `by="effective"` those
    whose effective date falls in it. Without `rule_history` no changes are listed;
    without `backend` no dependents are.
    """
    if not 1 <= hops <= MAX_HOPS:
        raise ValueError(f"hops must be 1 to {MAX_HOPS}")
    passages = passages or {}
    since = to_utc(since) if since is not None else None
    watched = watches(graph, reviewer)
    report = Watchlist(
        by=by,
        hops=hops,
        dependents_checked=backend is not None,
        changes_checked=rule_history is not None,
    )
    if not watched:
        return report
    starts = [since or w.watched_at or _now() for w in watched]
    by_pid: dict[str, list[Change]] = {}
    if rule_history is not None:
        changes = rule_history.changes(min(starts), by=by).changes
        for change in changes:
            # Version 1 is the corpus text, written with a rule's first amendment.
            if change.kind != "amended":
                continue
            by_pid.setdefault(change.pid, []).append(change)

    def changed(pid: str, start: datetime) -> list[Change]:
        key = (lambda c: c.recorded_at) if by == "recorded" else (lambda c: c.effective_date)
        return [c for c in by_pid.get(pid, []) if key(c) >= start]

    walked: dict[str, list[Any]] = {}
    for item, start in zip(watched, starts, strict=True):
        if backend is not None and item.pid not in walked:
            try:
                walked[item.pid] = list(backend.dependents(item.pid, hops))
            except Exception:  # noqa: BLE001 - report the rule without its dependents
                walked[item.pid] = []
                report.dependents_checked = False
        deps = walked.get(item.pid, [])
        changed_deps = []
        for dep in deps:
            found = changed(dep.pid, start)
            if found:
                document, document_id, passage_id = _rule(dep.pid, passages)
                changed_deps.append(
                    ChangedDependent(
                        pid=dep.pid,
                        document=document,
                        document_id=document_id,
                        passage_id=passage_id,
                        hops=dep.hops,
                        changes=found,
                    )
                )
        document, document_id, passage_id = _rule(item.pid, passages)
        report.items.append(
            WatchedRule(
                pid=item.pid,
                document=document,
                document_id=document_id,
                passage_id=passage_id,
                reviewer=item.reviewer,
                watched_at=item.watched_at,
                since=start,
                changes=changed(item.pid, start),
                dependents=len(deps),
                changed_dependents=changed_deps,
            )
        )
    return report
