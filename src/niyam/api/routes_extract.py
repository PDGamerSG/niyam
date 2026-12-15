"""Preview citation and term links from pasted text using only the passage corpus."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from functools import lru_cache
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictInt

from niyam.api import security
from niyam.api.deps import Services, get_services
from niyam.graph import citations
from niyam.graph.rule_context import rule_label
from niyam.graph.schema import _DEFINITION
from niyam.trust.applicability import document_id
from niyam.types import Passage

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


class ExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    document: str | StrictInt | None = None
    document_id: StrictInt | None = None


class Target(BaseModel):
    pid: str
    label: str
    quote: str
    confidence: float
    resolver: str = "rule"


class CitationMention(BaseModel):
    citation: str
    start: int
    end: int
    resolved: bool
    targets: list[Target]
    reason: str | None = None


class DefinedTerm(BaseModel):
    term: str
    start: int
    end: int
    defined_here: bool
    defining_pids: list[str]


class ExtractCounts(BaseModel):
    mentions: int
    resolved: int
    unresolved: int


class ExtractResponse(BaseModel):
    mentions: list[CitationMention]
    defined_terms: list[DefinedTerm]
    counts: ExtractCounts
    note: str = "Dry run. No text or graph changes were saved."


_limit_lock = Lock()


@lru_cache(maxsize=10_000)
def _window(client: str) -> deque[float]:
    return deque()


def _limit(request: Request) -> None:
    """Use the same minute limit as /ask without spending its daily model budget."""
    limit = security.describe()["ask_per_minute"]
    if not limit:
        return
    with _limit_lock:
        now = time.monotonic()
        window = _window(security._client(request))
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= limit:
            raise HTTPException(429, f"Rate limit of {limit} extractions a minute reached.")
        window.append(now)


@lru_cache(maxsize=1)
def _index(services: Services) -> tuple[citations.Resolver, dict[str, list[str]]]:
    """Index the corpus once. Pasted passages never enter this index."""
    corpus = list(services.passages().values())
    definitions = defaultdict(list)
    for passage in corpus:
        for term in set(_DEFINITION.findall(passage.text)):
            definitions[term].append(passage.pid)
    return citations.Resolver(corpus), dict(definitions)


def _source(body: ExtractRequest, resolver: citations.Resolver) -> Passage:
    doc = body.document_id
    if body.document is not None:
        try:
            named = document_id(body.document)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if doc is not None and named != doc:
            raise HTTPException(422, "document and document_id disagree")
        doc = named
    if doc is not None and doc not in resolver.first:
        raise HTTPException(422, "The document is missing from the corpus.")
    # ADGM ids start at 1. With no local book, explicit names and FSMR fallback still work.
    return Passage(pid="playground", passage_id="playground", document_id=doc or 0, text=body.text)


def _spans(text: str) -> Iterator[tuple[citations.Mention, int, int]]:
    """Recover offsets from the resolver's match starts, including repeated phrases."""
    patterns = (citations._START, citations._SHORT, citations._BOOK)
    starts = iter(sorted({m.start() for pattern in patterns for m in pattern.finditer(text)}))
    start = end = remaining = 0
    try:
        for mention in citations.mentions(text):
            if not remaining:
                start = next(pos for pos in starts if pos >= end)
                end = start + len(mention.citation)
                # Ask the parser how many numbers share this span. The next phrase
                # can be an identical list or range at a different position.
                remaining = sum(1 for _ in citations.mentions(mention.citation))
            yield mention, start, end
            remaining -= 1
    except ValueError as exc:
        # The input may fit in 6,000 characters but exceed Python's integer limit.
        raise HTTPException(422, "The citation range contains an invalid number.") from exc


def _terms(text: str, definitions: dict[str, list[str]]) -> list[DefinedTerm]:
    local = {m.span(1): m[1] for m in _DEFINITION.finditer(text)}
    names = definitions.keys() | set(local.values())
    if not names:
        return []
    # Use the graph build's case-sensitive, longest-name-first vocabulary.
    vocabulary = re.compile(r"\b(?:" + "|".join(sorted(names, key=len, reverse=True)) + r")\b")
    return [
        DefinedTerm(
            term=m[0],
            start=m.start(),
            end=m.end(),
            defined_here=m.span() in local,
            defining_pids=definitions.get(m[0], []),
        )
        for m in vocabulary.finditer(text)
    ]


@router.post("/extract", response_model_exclude_none=True)
def extract(body: ExtractRequest, request: Request, services: ServicesDep) -> ExtractResponse:
    """Preview the links a pasted rule would create, without writing to the graph."""
    _limit(request)
    resolver, definitions = _index(services)
    source = _source(body, resolver)
    passages = services.passages()
    found = []
    for mention, start, end in _spans(source.text):
        # Resolver.resolve merges repeated targets. Keep each mention for highlighting.
        pids, confidence = resolver.targets(source, mention)
        targets = [
            Target(
                pid=pid,
                label=rule_label(passages[pid]),
                quote=passages[pid].text[:300],
                confidence=confidence,
            )
            for pid in pids
        ]
        reason = None
        if not targets:
            if mention.number.startswith("("):
                reason = "A relative clause needs the enclosing rule number."
            elif not (mention.document or source.document_id):
                reason = "No match. Give the source rulebook for local references."
            else:
                reason = f"No matching passage for {mention.number or mention.citation}."
        found.append(
            CitationMention(
                citation=mention.citation,
                start=start,
                end=end,
                resolved=bool(targets),
                targets=targets,
                reason=reason,
            )
        )
    resolved = sum(m.resolved for m in found)
    return ExtractResponse(
        mentions=found,
        defined_terms=_terms(source.text, definitions),
        counts=ExtractCounts(
            mentions=len(found), resolved=resolved, unresolved=len(found) - resolved
        ),
    )
