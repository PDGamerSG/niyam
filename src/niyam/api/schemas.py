"""Request and response bodies of the HTTP API."""

from __future__ import annotations

import os
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from niyam.temporal.dated import AsOfCheck
from niyam.temporal.models import RuleVersion
from niyam.types import PathStep, Usage


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    # "auto" detects the language. Otherwise a code such as "en", "hi", "ta" or "hi-IN".
    language: str = "auto"
    # The default is "graph", or NIYAM_DEFAULT_RETRIEVER when set (the hosted service
    # sets "graph_adaptive").
    retriever: str = Field(default_factory=lambda: os.getenv("NIYAM_DEFAULT_RETRIEVER", "graph"))
    k: int = Field(default=10, ge=1, le=50)
    # Passed to the answer model: show graph paths as labels on the passages it receives.
    show_paths: bool = True
    # Look for one limiting rule the search missed and give it a place before the
    # answer is written. Off by default, so the default answer flow is unchanged.
    check_exceptions: bool = False
    as_of: date | None = None
    known_at: datetime | None = None


class CitedPassage(BaseModel):
    pid: str
    document_id: int | None = None
    passage_id: str = ""
    # The English source text, unchanged by translation.
    quote: str = ""
    # "seed" when search found it, otherwise the relation walked to reach it.
    origin: str = ""
    path: list[PathStep] = Field(default_factory=list)
    # The answer cites this passage as [P<tag>]: its rank in the retrieval, from 1.
    tag: int | None = None


class WalkDecision(BaseModel):
    """One passage the adaptive walk reached, and whether it took a place in the top k."""

    pid: str
    admitted: bool
    reason: str
    chance: float
    via: str = ""  # the search result it was reached from
    direction: str = ""  # "cited by the seed" or "cites the seed"
    citation: str = ""  # the citing words on the edge


class GraphRead(BaseModel):
    """One HydraDB read made while serving a request, in the order it ran."""

    label: str  # what the read was for, in plain words
    kind: str  # "cypher", "algo.MSpaths", "algo.SPpaths" or "algo.SSpaths"
    ms: float  # time to run the read and decode its rows, in milliseconds
    rows: int  # rows or paths returned
    consistency: str | None = None
    bookmark: str | None = None
    correlation_id: str


class Coverage(BaseModel):
    """Question words that occur in no passage of the corpus."""

    missing_terms: list[str] = Field(default_factory=list)
    note: str = ""


class ExceptionCheck(BaseModel):
    """The result of `check_exceptions` on POST /ask.

    `status` is "added" (the candidate took the last place in the evidence),
    "already_supplied" (the candidate was already in the evidence), "none_found"
    (no limiting rule was found next to the top results) or "not_run" (the check
    did not run, `reason` says why).
    """

    status: Literal["added", "already_supplied", "not_run", "none_found"]
    anchor_pid: str | None = None
    candidate_pid: str | None = None
    reason: str = ""
    # The candidate's [P<n>] number in the evidence the answer model received.
    supplied_tag: int | None = None
    # The passage that gave up its place to the candidate.
    displaced_pid: str | None = None
    # How the candidate is linked to the anchor: "cites the anchor" (an incoming
    # REFERS_TO edge), "cited by the anchor" (outgoing REFERS_TO) or "sibling clause"
    # (same parent by PART_OF, and its text names the anchor's clause).
    link: str = ""
    # The limiting words found in the candidate or the anchor, as quoted from the text.
    cue: str = ""
    quote: str = ""
    # Whether the answer cites the candidate. None when nothing was added or found.
    cited: bool | None = None
    candidates_checked: int = 0
    # True when the scan stopped at its cap before every neighbour was checked.
    clipped: bool = False
    warnings: list[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    answer: str
    language: str
    answer_english: str
    cited: list[CitedPassage]
    paths: list[PathStep]
    connections: list[list[PathStep]] = Field(default_factory=list)
    graph_bookmark: str | None = None
    graph_consistency: str | None = None
    # Result of checking the answer's citations and figures against the cited passages.
    citation_check: dict | None = None
    retriever_used: str
    # Set only for the adaptive retrievers: every passage the walk reached and why it
    # was or was not admitted. Empty for the other retrievers.
    walk: list[WalkDecision] = Field(default_factory=list)
    degraded: bool = False
    degraded_reasons: list[str] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    latency_ms: float
    # One id per request. Every HydraDB read for it carries this id as
    # `hydradb.correlation_id`.
    request_id: str = ""
    # Every HydraDB read made for this answer. Empty when no graph read ran.
    graph_reads: list[GraphRead] = Field(default_factory=list)
    coverage: Coverage = Field(default_factory=Coverage)
    # Set only when the request asked for `check_exceptions`.
    exception_check: ExceptionCheck | None = None
    as_of_check: AsOfCheck | None = None


class PassageOut(BaseModel):
    pid: str
    document_id: int
    passage_id: str
    text: str


class LinkedPassage(BaseModel):
    """A passage at the other end of a citation edge."""

    pid: str
    document_id: int | None = None
    passage_id: str = ""
    text: str = ""
    relation: str
    evidence: str = ""


class ReferencesResponse(BaseModel):
    pid: str
    references: list[LinkedPassage]


class AmendmentRequest(BaseModel):
    pid: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=200_000)
    effective_date: date
    # Where the change comes from, for example a circular number.
    source: str = Field(min_length=1, max_length=500)


class HistoryResponse(BaseModel):
    pid: str
    versions: list[RuleVersion]


class CheckResult(BaseModel):
    ok: bool
    detail: str = ""


class CitationPaths(BaseModel):
    paths: list[list[PathStep]]
    message: str | None = None


class HydraHealth(BaseModel):
    ready: bool | None = None
    query_failures: int | None = None
    query_timeouts: int | None = None
    cache_bytes: int | None = None
    mean_query_ms: float | None = None


class HealthResponse(BaseModel):
    hydradb: HydraHealth | None = None
    status: str  # "ok" when every check passes, otherwise "degraded"
    corpus: CheckResult
    graph: CheckResult
    llm: CheckResult
    translator: CheckResult
    # The dense index for the vector-seeded retrievers. Not part of `status`: while it
    # is building, those retrievers fall back to their keyword-seeded versions.
    vector_index: CheckResult | None = None
    passages: int = 0
    # Whether write routes need the API key, and the limits on /ask.
    access: dict = Field(default_factory=dict)
