"""Use rule history for the evidence of one answer, after retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from pydantic import BaseModel, Field

from niyam.temporal.history import RuleHistory
from niyam.types import PathStep, Retrieval


class VersionUsed(BaseModel):
    pid: str
    label: str
    version: int
    effective_from: datetime
    effective_to: datetime | None
    source: str


class AsOfCheck(BaseModel):
    as_of: date
    known_at: datetime | None
    versions_used: list[VersionUsed] = Field(default_factory=list)
    unchanged: int = 0
    dropped: list[str] = Field(default_factory=list)
    note: str = "Retrieval used the current corpus and citation graph."


@dataclass
class DatedEvidence:
    check: AsOfCheck
    texts: dict[str, str]

    def supports_quote(self, pid: str, quote: str) -> bool:
        if pid in self.check.dropped:
            return False
        return pid not in self.texts or quote in self.texts[pid]

    def supports(self, step: PathStep) -> bool:
        """A current graph edge may quote words that the dated rule lacks."""
        return step.to_pid not in self.check.dropped and self.supports_quote(
            step.from_pid, step.evidence
        )

    def apply(self, retrieval: Retrieval) -> Retrieval:
        """Keep the order and scores. Close gaps in the numbering after a drop."""
        if not self.texts and not self.check.dropped:
            return retrieval
        kept = []
        for hit in retrieval.passages:
            passage = hit.passage
            if passage.pid in self.check.dropped:
                continue
            if passage.pid in self.texts:
                passage = passage.model_copy(update={"text": self.texts[passage.pid]})
            path = hit.path if all(map(self.supports, hit.path)) else []
            kept.append(
                hit.model_copy(update={"passage": passage, "rank": len(kept) + 1, "path": path})
            )
        return retrieval.model_copy(update={"passages": kept})


def read_evidence(
    history: RuleHistory, retrieval: Retrieval, as_of: date, known_at: datetime | None
) -> DatedEvidence:
    """Finish every history read before changing the evidence for the answer."""
    from niyam.graph.rule_context import rule_label

    check = AsOfCheck(as_of=as_of, known_at=known_at)
    texts = {}
    for hit in retrieval.passages:
        passage = hit.passage
        pid = passage.pid
        if not history.is_recorded(pid):
            check.unchanged += 1
            continue
        if known_at is None:
            version = history.version_as_of(pid, as_of)
        else:
            version = history.replay(pid, as_of, known_at).version
        if version is None:
            check.dropped.append(pid)
        elif not version.recorded:
            # Replay before the first recorded version uses the corpus.
            check.unchanged += 1
        else:
            if version.text != passage.text:
                texts[pid] = version.text
            check.versions_used.append(
                VersionUsed(
                    pid=pid,
                    label=rule_label(passage),
                    version=version.version,
                    effective_from=version.effective_from,
                    effective_to=version.effective_until,
                    source=version.source,
                )
            )
    if check.dropped:
        check.note += " Dropped passages had no text in force on the requested date."
    return DatedEvidence(check, texts)
