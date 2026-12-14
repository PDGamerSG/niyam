"""Records returned by `RuleHistory`."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from niyam.types import PathStep


class RuleVersion(BaseModel):
    """One text of a rule and the time it was in force."""

    pid: str
    document_id: int | None = None
    passage_id: str = ""
    version: int
    text: str
    source: str = ""
    effective_from: datetime
    # When the next version took over. None while nothing has replaced it.
    effective_until: datetime | None = None
    superseded_by: int | None = None
    previous_version: int | None = None
    # "in_force": the version that applies today. "superseded": replaced by a later one.
    # "scheduled": its effective date is still to come.
    status: Literal["in_force", "superseded", "scheduled"] = "in_force"
    # False when the rule was never amended and the text comes from the corpus.
    recorded: bool = True
    recorded_at: datetime | None = None


class AmendmentResult(BaseModel):
    pid: str
    document_id: int | None = None
    passage_id: str = ""
    version: int
    previous_version: int | None = None
    effective_date: date
    source: str
    recorded_at: datetime
    # True when the amendment retired an earlier version (the graph wrote a supersede).
    superseded: bool = False
    warnings: list[str] = Field(default_factory=list)


class Change(BaseModel):
    """One amendment that falls inside a window."""

    pid: str
    document_id: int | None = None
    passage_id: str = ""
    kind: Literal["added", "amended"]
    version: int
    previous_version: int | None = None
    effective_date: datetime
    recorded_at: datetime
    source: str = ""
    old_text: str | None = None
    new_text: str


class ChangeSet(BaseModel):
    since: datetime
    until: datetime
    # "effective": by the date the change takes effect. "recorded": by when it was stored.
    by: Literal["effective", "recorded"]
    changes: list[Change] = Field(default_factory=list)
    # Versions retired inside the window, as (pid, version). Only filled for "recorded".
    retired: list[tuple[str, int]] = Field(default_factory=list)


class ImpactedRule(BaseModel):
    """A passage that cites the changed rule, directly (hops 1) or through one other (hops 2)."""

    pid: str
    document_id: int | None = None
    passage_id: str = ""
    text: str = ""
    hops: int
    # Edges from this passage to the changed rule, in walking order.
    path: list[PathStep] = Field(default_factory=list)
