"""Request and response records of the trust features."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Decision = Literal["approve", "reject"]
ReviewStatus = Literal["unreviewed", "approved", "rejected"]
Modality = Literal["must", "must not", "may", "should"]


# Reviewed citations


class EvidenceRecord(BaseModel):
    """One SelfGraph evidence record behind a citation edge."""

    source_id: str
    source_version: str = ""
    quote: str | None = None
    start_offset: int | None = None
    end_offset: int | None = None
    confidence: float | None = None


class CertificationMark(BaseModel):
    by: str
    at: datetime
    until: datetime | None = None


class ReviewRecord(BaseModel):
    """One review, stored as a SelfGraph decision trace with the edge as its step."""

    decision_id: str
    reviewer: str
    decision: Decision
    note: str = ""
    at: datetime


class CitationRecord(BaseModel):
    from_pid: str
    to_pid: str
    relation_id: str
    citation: str = ""
    # The text around the citing phrase, as the build stored it.
    context: str = ""
    resolver: str = ""
    confidence: float | None = None
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    status: ReviewStatus = "unreviewed"
    certified_by: str | None = None
    certified_at: datetime | None = None
    certifications: list[CertificationMark] = Field(default_factory=list)
    # Oldest first. The last one sets the status.
    reviews: list[ReviewRecord] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=200)
    decision: Decision
    note: str = Field(default="", max_length=4000)


class QueueItem(BaseModel):
    from_pid: str
    to_pid: str
    relation_id: str
    citation: str = ""
    context: str = ""
    resolver: str = ""
    confidence: float


class ReviewQueue(BaseModel):
    # Citation edges below full resolver confidence, not certified and not reviewed yet.
    pending: int
    items: list[QueueItem] = Field(default_factory=list)


# Answer checks


class CitedRef(BaseModel):
    pid: str
    # The number the answer uses for it, as in [P2]. Defaults to its place in the list.
    n: int | None = None


class AnswerCheckRequest(BaseModel):
    answer: str
    cited: list[CitedRef] = Field(default_factory=list)


class UnsupportedSentence(BaseModel):
    sentence: str
    cited: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


class UnsupportedFigure(BaseModel):
    figure: str
    kind: Literal["percentage", "period", "rule", "number"]
    sentence: str


class CitationCheck(BaseModel):
    # True when nothing below points at a problem (uncited sentences are reported only).
    ok: bool
    # SelfGraph's own verdict, before the opener and label filter and the figure check.
    selfgraph_ok: bool = True
    unsupported_sentences: list[UnsupportedSentence] = Field(default_factory=list)
    # Citation tags, such as "P7", that point at no cited passage.
    unknown_citations: list[str] = Field(default_factory=list)
    uncited_sentences: list[str] = Field(default_factory=list)
    unsupported_figures: list[UnsupportedFigure] = Field(default_factory=list)


# Obligation register


class Obligation(BaseModel):
    id: str = ""
    pid: str
    document_id: int | None = None
    passage_id: str = ""
    actor: str
    actor_entity: str = ""
    modality: Modality
    action: str
    condition: str = ""
    deadline: str = ""
    quote: str
    model: str = ""


class ObligationList(BaseModel):
    pid: str | None = None
    obligations: list[Obligation] = Field(default_factory=list)
    # Records the model returned that failed validation, with the reason.
    rejected: list[str] = Field(default_factory=list)
    # True when they were already stored and no model call was made.
    stored: bool = False
