"""Seed the trust features with labelled demo records, so the hosted pages are not empty.

    niyam demo seed

The records are in `seed.json`, next to this file. They are about a fictional firm,
"Example Pay Ltd (fictional demo firm)", an ADGM payment services and e-money firm
with no retail investment business. Every reviewer name ends with " (demo)", every
invented rationale, reason or note says it is demo data, and every amendment names
"Simulated circular for the demo (not a real ADGM amendment)" as its source.

Everything is written through the same functions the API routes call:

1. applicability assessments (`trust.applicability.assess`);
2. watchlist entries (`trust.watchlist.watch`);
3. obligations (`trust.obligations.validate` and `store`). They were extracted once
   with the LLM and saved in `seed.json`, so seeding makes no model call. The quote
   check still runs: a record whose quote is not in the passage is not stored;
4. citation reviews (`trust.review.review`);
5. amendments (`RuleHistory.amend`). They are recorded after the first assessments,
   so the assessment of an amended rule shows as stale;
6. later assessments that supersede earlier ones;
7. a withdrawal (`trust.applicability.withdraw`).

The seed is idempotent. Each record is looked up first and skipped when it is
already there. A rule or citation link that is not in the graph is skipped with a
note, not an error.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from importlib import resources
from typing import Any

from niyam.trust import applicability, obligations, review, watchlist
from niyam.trust.models import Obligation
from niyam.types import Passage

KINDS = (
    "assessments",
    "watchlist",
    "obligations",
    "reviews",
    "amendments",
    "reassessments",
    "withdrawals",
)
DEMO_SUFFIX = " (demo)"
AMENDMENT_SOURCE = "Simulated circular for the demo (not a real ADGM amendment)"
FIRM = "Example Pay Ltd (fictional demo firm)"


def load(path: str | None = None) -> dict[str, Any]:
    """The seed records: `seed.json` in this package, or the file at `path`."""
    if path:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    text = resources.files("niyam.demo").joinpath("seed.json").read_text(encoding="utf-8")
    return json.loads(text)


@dataclass
class Report:
    written: dict[str, int] = field(default_factory=lambda: dict.fromkeys(KINDS, 0))
    skipped: dict[str, int] = field(default_factory=lambda: dict.fromkeys(KINDS, 0))
    notes: list[str] = field(default_factory=list)

    @property
    def total_written(self) -> int:
        return sum(self.written.values())

    def lines(self) -> list[str]:
        out = [
            f"{kind}: wrote {self.written[kind]}, skipped {self.skipped[kind]}" for kind in KINDS
        ]
        return out + [f"  note: {note}" for note in self.notes]


def label_problems(data: Mapping[str, Any]) -> list[str]:
    """Records whose labels do not say they are demo data. Empty when all are labelled."""
    problems = []
    for kind in KINDS:
        for i, item in enumerate(data.get(kind, [])):
            where = f"{kind}[{i}]"
            reviewer = item.get("reviewer")
            if reviewer is not None and not reviewer.endswith(DEMO_SUFFIX):
                problems.append(f"{where}: reviewer {reviewer!r} does not end with (demo)")
            for key in ("rationale", "reason", "note"):
                if key in item and "demo" not in item[key].lower():
                    problems.append(f"{where}: {key} does not say it is demo data")
            if kind == "amendments" and item.get("source") != AMENDMENT_SOURCE:
                problems.append(f"{where}: source is not {AMENDMENT_SOURCE!r}")
    return problems


class _Seeder:
    def __init__(
        self,
        graph: Any,
        rule_history: Any,
        passages: Mapping[str, Passage],
        log: Callable[[str], None],
    ):
        self.graph = graph
        self.history = rule_history
        self.passages = passages
        self.log = log
        self.report = Report()

    def _wrote(self, kind: str, what: str) -> None:
        self.report.written[kind] += 1
        self.log(f"{kind}: wrote {what}")

    def _skip(self, kind: str, what: str, note: str | None = None) -> None:
        self.report.skipped[kind] += 1
        if note:
            self.report.notes.append(f"{kind}: {what}: {note}")
            self.log(f"{kind}: skipped {what}: {note}")
        else:
            self.log(f"{kind}: skipped {what} (already there)")

    def _known(self, kind: str, pid: str, what: str) -> bool:
        if pid in self.passages:
            return True
        self._skip(kind, what, f"passage {pid} is not in the corpus")
        return False

    # One function per kind.

    def assess(self, kind: str, item: Mapping[str, Any]) -> None:
        pid, what = item["pid"], item.get("rule", item["pid"])
        if not self._known(kind, pid, what):
            return
        try:
            found = applicability.history(self.graph, pid)
        except applicability.UnknownPassage:
            found = None
        if found and any(
            a.reviewer == item["reviewer"]
            and a.verdict == item["verdict"]
            and a.rationale == item["rationale"]
            for a in found.history
        ):
            self._skip(kind, what)
            return
        try:
            applicability.assess(
                self.graph,
                pid,
                item["verdict"],
                item["reviewer"],
                item["rationale"],
                passages=self.passages,
            )
        except applicability.UnknownPassage:
            self._skip(kind, what, f"passage {pid} is not in the graph")
            return
        self._wrote(kind, f"{what} {item['verdict']}")

    def watch(self, item: Mapping[str, Any]) -> None:
        kind, pid = "watchlist", item["pid"]
        what = f"{item.get('rule', pid)} for {item['reviewer']}"
        if not self._known(kind, pid, what):
            return
        if any(w.pid == pid for w in watchlist.watches(self.graph, item["reviewer"])):
            self._skip(kind, what)
            return
        try:
            watchlist.watch(self.graph, pid, item["reviewer"])
        except applicability.UnknownPassage:
            self._skip(kind, what, f"passage {pid} is not in the graph")
            return
        self._wrote(kind, what)

    def obligations(self, item: Mapping[str, Any]) -> None:
        kind, pid = "obligations", item["pid"]
        what = item.get("rule", pid)
        if not self._known(kind, pid, what):
            return
        if self.graph.entities.get("passage:" + pid) is None:
            self._skip(kind, what, f"passage {pid} is not in the graph")
            return
        if obligations.stored(self.graph, pid):
            self._skip(kind, what)
            return
        passage = self.passages[pid]
        found = obligations.validate(passage, list(item["items"]), item.get("model", ""))
        for reason in found.rejected:
            self.report.notes.append(f"{kind}: {what}: {reason}")
        if not found.obligations:
            self._skip(kind, what, "no record passed the quote check")
            return
        obligations.store(self.graph, passage, found)
        self._wrote(kind, f"{what} ({len(found.obligations)} records)")

    def review(self, item: Mapping[str, Any]) -> None:
        kind = "reviews"
        src, dst = item["from_pid"], item["to_pid"]
        what = f"{item.get('citation') or src} ({src} -> {dst})"
        try:
            record = review.citation(self.graph, src, dst)
        except review.UnknownCitation:
            self._skip(kind, what, "citation link is not in the graph")
            return
        if any(
            r.reviewer == item["reviewer"] and r.decision == item["decision"]
            for r in record.reviews
        ):
            self._skip(kind, what)
            return
        review.review(self.graph, src, dst, item["reviewer"], item["decision"], item["note"])
        self._wrote(kind, f"{what} {item['decision']}")

    def amend(self, item: Mapping[str, Any]) -> None:
        kind, pid = "amendments", item["pid"]
        what = item.get("rule", pid)
        if not self._known(kind, pid, what):
            return
        if self.history is None:
            self._skip(kind, what, "no rule history")
            return
        versions = self.history.history(pid)
        if any(v.source == item["source"] and v.text == item["text"] for v in versions):
            self._skip(kind, what)
            return
        result = self.history.amend(
            pid, item["text"], date.fromisoformat(item["effective_date"]), item["source"]
        )
        self._wrote(kind, f"{what} version {result.version} from {result.effective_date}")

    def withdraw(self, item: Mapping[str, Any]) -> None:
        kind, pid = "withdrawals", item["pid"]
        what = item.get("rule", pid)
        if not self._known(kind, pid, what):
            return
        try:
            found = applicability.history(self.graph, pid)
        except applicability.UnknownPassage:
            self._skip(kind, what, f"passage {pid} is not in the graph")
            return
        if any(a.withdrawn_reason == item["reason"] for a in found.history):
            self._skip(kind, what)
            return
        try:
            applicability.withdraw(
                self.graph, pid, item["reviewer"], item["reason"], passages=self.passages
            )
        except (applicability.NoActiveAssessment, applicability.UnknownPassage):
            self._skip(kind, what, "no active assessment to withdraw")
            return
        self._wrote(kind, what)

    def run(self, data: Mapping[str, Any]) -> Report:
        for item in data.get("assessments", []):
            self.assess("assessments", item)
        for item in data.get("watchlist", []):
            self.watch(item)
        for item in data.get("obligations", []):
            self.obligations(item)
        for item in data.get("reviews", []):
            self.review(item)
        for item in data.get("amendments", []):
            self.amend(item)
        for item in data.get("reassessments", []):
            self.assess("reassessments", item)
        for item in data.get("withdrawals", []):
            self.withdraw(item)
        return self.report


def seed(
    graph: Any,
    rule_history: Any,
    passages: Mapping[str, Passage],
    data: Mapping[str, Any] | None = None,
    log: Callable[[str], None] = lambda _: None,
) -> Report:
    """Write the demo records that are not there yet. Returns what was written and skipped.

    `graph` is the regulation graph (`SyncSelfGraph`), `rule_history` a `RuleHistory`
    (or None to skip amendments) and `passages` the corpus by pid.
    """
    data = load() if data is None else data
    problems = label_problems(data)
    if problems:
        raise ValueError("demo records must be labelled: " + "; ".join(problems))
    return _Seeder(graph, rule_history, passages, log).run(data)


def obligation_records(found: list[Obligation]) -> list[dict[str, str]]:
    """The fields of extracted obligations that `seed.json` keeps."""
    keep = {"actor", "modality", "action", "condition", "deadline", "quote"}
    return [ob.model_dump(include=keep) for ob in found]
