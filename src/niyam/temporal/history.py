"""Rule history on SelfGraph's versioned facts.

The graph model, in its own SelfGraph namespace:

    (Rule)-[HAS_TEXT {version, source, pid}]->(RuleVersion {text, version, ...})
    (RuleVersion new)-[SUPERSEDES {source}]->(RuleVersion old)

`HAS_TEXT` allows one per rule (`from.max_count: 1`) and the graph runs with
`contradiction="supersede"`. So when an amendment writes a new `HAS_TEXT` with its
effective date as `event_time`, SelfGraph retires the older one: it keeps the old
version, marks it with `invalidated_at` and `invalidated_by`, and answers `as_of`
reads with whichever version was in force at that time. `graph.diff` lists what was
recorded in a window. None of that is reimplemented here.

A rule is written to the graph the first time it is amended. Until then its text is
the corpus text, reported as version 1 with `recorded=False`.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any, Literal

from niyam.config import Settings
from niyam.graph.backend import GraphBackend
from niyam.temporal.models import (
    AmendmentResult,
    Change,
    ChangeSet,
    ImpactedRule,
    Replay,
    RuleVersion,
    TimelineEntry,
)
from niyam.temporal.stores import hydradb_store, local_store
from niyam.types import Passage, PathStep

NAMESPACE = "niyam-rules"
# The effective date given to the corpus text of a rule when it is first written.
BASELINE = date(1970, 1, 1)
BASELINE_TIME = datetime(1970, 1, 1, tzinfo=UTC)
ORIGINAL_SOURCE = "original text"

HAS_TEXT = "HAS_TEXT"
SUPERSEDES = "SUPERSEDES"

SCHEMA: dict[str, Any] = {
    "entities": [
        {"name": "Rule", "description": "One regulatory passage, identified by its pid."},
        {"name": "RuleVersion", "description": "One text of a rule, from one effective date."},
    ],
    "relations": [
        {
            "type": HAS_TEXT,
            "from": {"types": ["Rule"], "max_count": 1},
            "to": {"types": ["RuleVersion"]},
        },
        {
            "type": SUPERSEDES,
            "from": {"types": ["RuleVersion"]},
            "to": {"types": ["RuleVersion"]},
        },
    ],
}

TimeLike = date | datetime | str


class UnknownRule(KeyError):
    """The pid is neither in the history graph nor in the passages it was given."""


def to_utc(value: TimeLike) -> datetime:
    """A date means midnight UTC. A naive datetime means UTC."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)  # "2025-04-01" reads as midnight
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return datetime.combine(value, time.min, tzinfo=UTC)


def rule_id(pid: str) -> str:
    return f"rule:{pid}"


def version_id(pid: str, version: int) -> str:
    return f"ruleversion:{pid}-v{version}"


def impact(
    pid: str,
    backend: GraphBackend,
    hops: int = 1,
    relations: Sequence[str] = ("REFERS_TO",),
    passages: Mapping[str, Passage] | None = None,
) -> list[ImpactedRule]:
    """Passages that cite `pid`, found by walking citation edges backwards.

    `hops=1` gives the passages that cite it directly; `hops=2` adds the passages that
    cite those. Each comes with its path to `pid`. `passages` fills in their text.
    """
    if hops not in (1, 2):
        raise ValueError("hops must be 1 or 2")
    passages = passages or {}
    paths: dict[str, list[PathStep]] = {pid: []}
    frontier = [pid]
    found: list[ImpactedRule] = []
    for hop in range(1, hops + 1):
        reached: list[str] = []
        for edge in backend.in_edges(frontier, relations):
            citing = edge.from_pid
            if citing in paths:
                continue
            paths[citing] = [edge, *paths.get(edge.to_pid, [])]
            reached.append(citing)
            passage = passages.get(citing)
            found.append(
                ImpactedRule(
                    pid=citing,
                    document_id=passage.document_id if passage else None,
                    passage_id=passage.passage_id if passage else "",
                    text=passage.text if passage else "",
                    hops=hop,
                    path=paths[citing],
                )
            )
        frontier = reached
        if not frontier:
            break
    return found


class RuleHistory:
    """Versions of rules: amend, read as of a date, list history, changes and impact.

    `store` is any SelfGraph store. Use `RuleHistory.local()` for an embedded graph
    with no server, and `RuleHistory.from_settings()` for HydraDB.
    """

    def __init__(
        self,
        store: Any,
        passages: Mapping[str, Passage] | Iterable[Passage] | None = None,
        *,
        namespace: str = NAMESPACE,
        on_close: Callable[[], None] | None = None,
    ):
        from selfgraph import SyncSelfGraph

        self._graph = SyncSelfGraph(
            store, schema=SCHEMA, contradiction="supersede", namespace=namespace
        )
        if passages is None:
            self._passages: dict[str, Passage] = {}
        elif isinstance(passages, Mapping):
            self._passages = dict(passages)
        else:
            self._passages = {p.pid: p for p in passages}
        self._on_close = on_close
        self._lock = threading.RLock()

    @classmethod
    def local(
        cls,
        path: str | Path | None = None,
        passages: Mapping[str, Passage] | Iterable[Passage] | None = None,
    ) -> RuleHistory:
        """An embedded graph. With no path it lives in a temporary folder."""
        local = local_store(path)
        return cls(local.store, passages, on_close=local.cleanup)

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        passages: Mapping[str, Passage] | Iterable[Passage] | None = None,
    ) -> RuleHistory:
        """A graph on the HydraDB node named in the settings."""
        return cls(hydradb_store(settings), passages)

    @property
    def graph(self) -> Any:
        """The underlying `SyncSelfGraph`."""
        return self._graph

    def close(self) -> None:
        self._graph.close()
        if self._on_close:
            self._on_close()
            self._on_close = None

    def __enter__(self) -> RuleHistory:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # Writing

    def register(
        self,
        passage: Passage,
        effective_date: TimeLike | None = None,
        source: str = ORIGINAL_SOURCE,
    ) -> RuleVersion:
        """Write a rule and its first text. Does nothing if the rule is already stored."""
        with self._lock:
            self._passages.setdefault(passage.pid, passage)
            if self._graph.entities.get(rule_id(passage.pid)) is None:
                when = to_utc(effective_date or BASELINE)
                self._write_version(
                    passage.pid, 1, passage.text, when, source, previous=None, passage=passage
                )
            return self.history(passage.pid)[0]

    def amend(
        self, pid: str, new_text: str, effective_date: TimeLike, source: str
    ) -> AmendmentResult:
        """Give a rule a new text from `effective_date`. The older text stays in history."""
        if not new_text.strip():
            raise ValueError("new_text is empty")
        if not source.strip():
            raise ValueError("source is empty; give the circular or notice that made the change")
        when = to_utc(effective_date)
        with self._lock:
            if self._graph.entities.get(rule_id(pid)) is None:
                passage = self._passages.get(pid)
                if passage is None:
                    raise UnknownRule(pid)
                self.register(passage)
            number = 1 + max(
                int(rel.properties.get("version", 0)) for rel in self._text_relations(pid)
            )
            previous = self.version_as_of(pid, when)
            result = self._write_version(
                pid,
                number,
                new_text,
                when,
                source,
                previous=previous.version if previous else None,
                passage=self._passages.get(pid),
            )
        warnings = [w.code for w in result.warnings]
        written = next(r for r in result.relations if r.type == HAS_TEXT)
        passage = self._passages.get(pid)
        return AmendmentResult(
            pid=pid,
            document_id=passage.document_id if passage else None,
            passage_id=passage.passage_id if passage else "",
            version=number,
            previous_version=previous.version if previous else None,
            effective_date=when.date(),
            source=source,
            recorded_at=written.created_at,
            superseded=previous is not None,
            warnings=warnings,
        )

    def _write_version(
        self,
        pid: str,
        number: int,
        text: str,
        when: datetime,
        source: str,
        *,
        previous: int | None,
        passage: Passage | None,
    ) -> Any:
        entities: list[dict[str, Any]] = []
        if number == 1:
            props: dict[str, Any] = {"pid": pid}
            if passage is not None:
                props |= {"document_id": passage.document_id, "passage_id": passage.passage_id}
            name = (
                f"Document {passage.document_id} passage {passage.passage_id}"
                if passage
                else pid
            )
            entities.append({"id": rule_id(pid), "type": "Rule", "name": name, "properties": props})
        entities.append(
            {
                "id": version_id(pid, number),
                "type": "RuleVersion",
                "name": f"{pid} version {number}",
                "properties": {
                    "pid": pid,
                    "version": number,
                    "text": text,
                    "source": source,
                    "effective_date": when.isoformat(),
                    "previous_version": previous,
                },
            }
        )
        relations: list[dict[str, Any]] = [
            {
                "from_entity": rule_id(pid),
                "type": HAS_TEXT,
                "to_entity": version_id(pid, number),
                "properties": {"pid": pid, "version": number, "source": source},
                "event_time": when.isoformat(),
            }
        ]
        if previous is not None:
            relations.append(
                {
                    "from_entity": version_id(pid, number),
                    "type": SUPERSEDES,
                    "to_entity": version_id(pid, previous),
                    "properties": {"source": source},
                    "event_time": when.isoformat(),
                }
            )
        return self._graph.insert.facts({"entities": entities, "relations": relations})

    # Reading

    def is_recorded(self, pid: str) -> bool:
        return self._graph.entities.get(rule_id(pid)) is not None

    def version_as_of(self, pid: str, when: TimeLike) -> RuleVersion | None:
        """The text in force at `when`, or None if the rule had no text then."""
        at = to_utc(when)
        if not self.is_recorded(pid):
            baseline = self._baseline(pid)
            return baseline if at >= baseline.effective_from else None
        walk = self._graph.neighbors(
            rule_id(pid), direction="out", types=[HAS_TEXT], depth=1, as_of=at
        )
        texts = {n.entity.id: n.entity for n in walk.neighbors}
        for rel in walk.relations:
            if rel.type == HAS_TEXT and rel.to_entity in texts:
                return self._version(pid, rel, texts[rel.to_entity].properties)
        return None

    def current(self, pid: str) -> RuleVersion | None:
        """The text in force now. Asked as of now, so a scheduled amendment is not yet shown."""
        return self.version_as_of(pid, datetime.now(UTC))

    def history(self, pid: str) -> list[RuleVersion]:
        """Every version of a rule, oldest effective date first."""
        if not self.is_recorded(pid):
            return [self._baseline(pid)]
        relations = self._text_relations(pid)
        by_relation = {rel.id: int(rel.properties.get("version", 0)) for rel in relations}
        versions = []
        for rel in relations:
            entity = self._graph.entities.get(rel.to_entity)
            props = entity.properties if entity else {}
            versions.append(self._version(pid, rel, props, by_relation))
        return sorted(versions, key=lambda v: (v.effective_from, v.version))

    def changes(
        self,
        since: TimeLike,
        until: TimeLike | None = None,
        by: Literal["effective", "recorded"] = "effective",
    ) -> ChangeSet:
        """Amendments in a window.

        `by="effective"`: those whose effective date is in `[since, until]`.
        `by="recorded"`: those stored in `(since, until]`, read with SelfGraph's `graph.diff`.
        """
        start = to_utc(since)
        end = to_utc(until) if until is not None else datetime.now(UTC)
        if end < start:
            raise ValueError("until is before since")
        retired: list[tuple[str, int]] = []
        if by == "recorded":
            diff = self._graph.diff(start, end)
            added = [r for r in diff.relations_added if r.type == HAS_TEXT]
            retired = sorted(
                (str(r.properties.get("pid", "")), int(r.properties.get("version", 0)))
                for r in diff.relations_retired
                if r.type == HAS_TEXT
            )
        elif by == "effective":
            added = [
                r
                for r in self._all_text_relations()
                if r.event_time is not None and start <= r.event_time <= end
            ]
        else:
            raise ValueError(f"by must be 'effective' or 'recorded', not {by!r}")
        changes = [self._change(rel) for rel in added]
        changes.sort(key=lambda c: (c.effective_date, c.recorded_at, c.pid, c.version))
        return ChangeSet(since=start, until=end, by=by, changes=changes, retired=retired)

    def replay(self, pid: str, effective: TimeLike, known_at: TimeLike) -> Replay:
        """The text of a rule in force on `effective`, as the graph knew it at `known_at`.

        SelfGraph keeps two times. `as_of` picks the version in force on a date, and
        `known_at` ignores everything written after that moment, so an amendment or a
        correction recorded later does not change what an audit of that day reads.
        """
        at, known = to_utc(effective), to_utc(known_at)
        now = self.version_as_of(pid, at)
        version: RuleVersion | None = None
        basis: Literal["graph", "corpus", "none"] = "none"
        if self.is_recorded(pid):
            walk = self._graph.neighbors(
                rule_id(pid), direction="out", types=[HAS_TEXT], depth=1, as_of=at, known_at=known
            )
            texts = {n.entity.id: n.entity for n in walk.neighbors}
            for rel in walk.relations:
                if rel.type == HAS_TEXT and rel.to_entity in texts:
                    version = self._version(pid, rel, texts[rel.to_entity].properties)
                    retired_later = rel.invalidated_known_at and rel.invalidated_known_at > known
                    if retired_later:
                        version.effective_until = None
                        version.superseded_by = None
                    version.status = "in_force"
                    basis = "graph"
                    break
            if version is None and self._recorded_after(pid, known):
                version, basis = self._baseline(pid), "corpus"
        else:
            version, basis = self._baseline(pid), "corpus"
        if version is not None and at < version.effective_from:
            version, basis = None, "none"
        changed = (version.text if version else None) != (now.text if now else None)
        return Replay(
            pid=pid,
            effective=at,
            known_at=known,
            basis=basis,
            version=version,
            now=now,
            changed_since=changed,
        )

    def _recorded_after(self, pid: str, known: datetime) -> bool:
        """True when the rule's first version was written after `known`."""
        first = min((r.created_at for r in self._text_relations(pid)), default=None)
        return first is not None and first > known

    def timeline(self, pid: str) -> list[TimelineEntry]:
        """Everything the graph recorded about a rule, oldest first, from `graph.diff`."""
        if not self.is_recorded(pid):
            if pid not in self._passages:
                raise UnknownRule(pid)
            return []
        entries: list[TimelineEntry] = []
        cursor = None
        while True:
            diff = self._graph.diff(BASELINE_TIME, entity=rule_id(pid), cursor=cursor)
            for event in diff.timeline():
                entries.append(self._timeline_entry(event))
            cursor = diff.next_cursor
            if not cursor:
                return entries

    def _timeline_entry(self, event: Any) -> TimelineEntry:
        record = event.record
        props = dict(getattr(record, "properties", {}) or {})
        text = ""
        if getattr(record, "type", "") == HAS_TEXT:
            entity = self._graph.entities.get(record.to_entity)
            text = str(entity.properties.get("text", "")) if entity else ""
        version = props.get("version")
        return TimelineEntry(
            at=event.at,
            change=event.change,
            record_id=record.id,
            version=int(version) if version is not None else None,
            effective_date=getattr(record, "event_time", None),
            source=str(props.get("source", "")),
            text=text,
        )

    def impact(
        self,
        pid: str,
        backend: GraphBackend,
        hops: int = 1,
        relations: Sequence[str] = ("REFERS_TO",),
    ) -> list[ImpactedRule]:
        """Passages that cite `pid`, found by walking citation edges backwards.

        `hops=1` gives the passages that cite it directly; `hops=2` adds the passages
        that cite those. Each comes with its path to the changed rule.
        """
        return impact(pid, backend, hops=hops, relations=relations, passages=self._passages)

    # Helpers

    def _baseline(self, pid: str) -> RuleVersion:
        passage = self._passages.get(pid)
        if passage is None:
            raise UnknownRule(pid)
        return RuleVersion(
            pid=pid,
            document_id=passage.document_id,
            passage_id=passage.passage_id,
            version=1,
            text=passage.text,
            source=ORIGINAL_SOURCE,
            effective_from=to_utc(BASELINE),
            recorded=False,
        )

    def _pages(self, **filters: Any) -> list[Any]:
        items: list[Any] = []
        cursor = None
        while True:
            page = self._graph.relations.list(
                include_invalidated=True, cursor=cursor, limit=500, **filters
            )
            items.extend(page.items)
            cursor = page.next_cursor
            if not cursor:
                return items

    def _text_relations(self, pid: str) -> list[Any]:
        return self._pages(from_entity=rule_id(pid), type=HAS_TEXT)

    def _all_text_relations(self) -> list[Any]:
        return self._pages(type=HAS_TEXT)

    def _version(
        self,
        pid: str,
        rel: Any,
        props: Mapping[str, Any],
        by_relation: Mapping[str, int] | None = None,
    ) -> RuleVersion:
        now = datetime.now(UTC)
        start = rel.event_time or rel.created_at
        end = rel.invalidated_at
        if start > now:
            status = "scheduled"
        elif end is not None and end <= now:
            status = "superseded"
        else:
            status = "in_force"
        superseded_by = None
        if rel.invalidated_by:
            if by_relation and rel.invalidated_by in by_relation:
                superseded_by = by_relation[rel.invalidated_by]
            else:
                newer = self._graph.relations.versions(rel.invalidated_by)
                superseded_by = int(newer[0].properties.get("version", 0)) if newer else None
        passage = self._passages.get(pid)
        return RuleVersion(
            pid=pid,
            document_id=passage.document_id if passage else None,
            passage_id=passage.passage_id if passage else "",
            version=int(rel.properties.get("version", props.get("version", 0))),
            text=str(props.get("text", "")),
            source=str(rel.properties.get("source", props.get("source", ""))),
            effective_from=start,
            effective_until=end,
            superseded_by=superseded_by,
            previous_version=props.get("previous_version"),
            status=status,
            recorded=True,
            recorded_at=rel.created_at,
        )

    def _change(self, rel: Any) -> Change:
        pid = str(rel.properties.get("pid", rel.from_entity.removeprefix("rule:")))
        number = int(rel.properties.get("version", 0))
        entity = self._graph.entities.get(rel.to_entity)
        props = entity.properties if entity else {}
        previous = props.get("previous_version")
        old_text = None
        if previous is not None:
            old = self._graph.entities.get(version_id(pid, int(previous)))
            old_text = str(old.properties.get("text", "")) if old else None
        passage = self._passages.get(pid)
        return Change(
            pid=pid,
            document_id=passage.document_id if passage else None,
            passage_id=passage.passage_id if passage else "",
            kind="added" if number == 1 else "amended",
            version=number,
            previous_version=previous,
            effective_date=rel.event_time or rel.created_at,
            recorded_at=rel.created_at,
            source=str(rel.properties.get("source", "")),
            old_text=old_text,
            new_text=str(props.get("text", "")),
        )
