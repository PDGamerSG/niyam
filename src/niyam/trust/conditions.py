"""Review checklist: the conditions and exceptions written in a set of rules.

`GET /conditions?pid=...` scans the full English text of the given rules, and of the
rules one citation away from them, for six phrases that often limit a duty:
"unless", "subject to", "except where", "does not apply", "notwithstanding" and
"provided that". Each match is returned as an exact slice of the source text, with
its start and end offsets, so a reviewer can open the rule and read it in place.

This is a lexical pass. A match is a question for a reviewer, not a finding that a
duty does or does not apply. A condition found in a nearby rule may concern only part
of the rule it cites. Nothing here calls a model, extracts obligations or writes to
any graph.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import nullcontext
from typing import Any, Literal

from pydantic import BaseModel, Field

from niyam.graph.aliases import ALIASES
from niyam.graph.backend import GraphBackend, capture_reads, label_reads
from niyam.trust.models import Obligation
from niyam.types import Passage, PathStep

MAX_PIDS = 10
# Linked rules read per input rule, in each direction.
MAX_NEIGHBOURS = 8
# Longest quote returned. A longer clause is cut around the phrase.
MAX_QUOTE = 600
CUES = (
    "unless",
    "subject to",
    "except where",
    "does not apply",
    "notwithstanding",
    "provided that",
)
NO_MATCH = "No matching phrase found in the rules checked."

Direction = Literal["self", "incoming", "outgoing"]
ObligationStatus = Literal["stored", "none stored", "unavailable", "not checked"]

_CUE = re.compile(r"\b(" + "|".join(c.replace(" ", r"\s+") for c in CUES) + r")\b", re.I)
_NEGATION = re.compile(r"\b(?:not|no|never|neither|nor)\b", re.I)


class Condition(BaseModel):
    """One phrase that may limit a duty, quoted from the source rule."""

    # The input rule this item is about.
    origin_pid: str
    # The rule whose text holds the quote.
    source_pid: str
    # Short name of the source rule, for example "COBS 20.12.3".
    rule_label: str
    # "self": the input rule itself. "incoming": a rule that cites the input rule.
    # "outgoing": a rule that the input rule cites.
    direction: Direction
    # The phrase found, lower case, for example "does not apply".
    cue: str
    # Exactly `source text[start:end]`.
    quote: str
    start: int
    end: int
    # The one rule a citation inside the quote points to, when there is exactly one.
    target_pid: str | None = None
    target_label: str = ""
    # Every rule a citation inside the quote points to. More than one means the
    # target is ambiguous and `target_pid` is null.
    target_pids: list[str] = Field(default_factory=list)
    # The citation text the link was built from, for example "Rule 20.12.2".
    citation: str = ""
    # Offsets of the phrase inside the source text.
    cue_start: int
    cue_end: int
    # True when the quote contains a negation such as "not" or "no".
    negation: bool = False
    # True when the clause was longer than the quote and was cut.
    clipped: bool = False
    # Other input rules this same quote is relevant to.
    also_for: list[str] = Field(default_factory=list)


class Conditions(BaseModel):
    items: list[Condition] = Field(default_factory=list)
    # Rules whose text was scanned.
    checked: int = 0
    # Linked rules that were not scanned: over the cap or missing from the corpus.
    skipped: int = 0
    warnings: list[str] = Field(default_factory=list)
    # The input rules, in order, without repeats.
    pids: list[str] = Field(default_factory=list)
    # The rules scanned, in scan order.
    checked_pids: list[str] = Field(default_factory=list)
    # True when the citation links were read from the graph.
    graph_checked: bool = False
    # Obligations already stored for the input rules. None are extracted here.
    obligations: list[Obligation] = Field(default_factory=list)
    obligations_status: ObligationStatus = "not checked"
    message: str | None = None
    cues: list[str] = Field(default_factory=lambda: list(CUES))
    notice: str = (
        "Phrases found by a text search. Each is a question for a reviewer, "
        "not a finding that a duty applies or does not apply."
    )


def rule_label(passage: Passage | None, pid: str = "") -> str:
    """A short name such as "COBS 19.19.1(2)", or the pid when the rule is unknown."""
    if passage is None:
        return pid
    number = re.sub(r"\.(?=\()", "", passage.passage_id)
    names = ALIASES.get(passage.document_id)
    if names:
        return f"{names[0]} {number}"
    return f"Document {passage.document_id}, {number}"


def _clause(text: str, start: int, end: int) -> tuple[int, int]:
    """The clause around `text[start:end]`.

    A clause ends at a line break, a semicolon or a full stop followed by a space or
    the end of the text, so dotted addresses such as "Rule 20.12.2" stay whole.
    """
    left = 0
    for match in re.finditer(r"\n|;|\.(?=\s)", text[:start]):
        left = match.end()
    right = len(text)
    stop = re.compile(r"\n|;|\.(?=\s|$)").search(text, end)
    if stop:
        right = stop.start() if stop.group() == "\n" else stop.end()
    while left < start and text[left].isspace():
        left += 1
    while right > end and text[right - 1].isspace():
        right -= 1
    return left, right


def find_cues(text: str) -> list[tuple[str, int, int, int, int, bool]]:
    """Every cue in `text`: (cue, cue start, cue end, quote start, quote end, clipped)."""
    found = []
    for match in _CUE.finditer(text):
        left, right = _clause(text, match.start(), match.end())
        clipped = False
        if right - left > MAX_QUOTE:
            # Keep the phrase and what follows it, which usually names the condition.
            left = max(left, match.start() - MAX_QUOTE // 3)
            right = min(right, left + MAX_QUOTE)
            clipped = True
        cue = " ".join(match.group().lower().split())
        found.append((cue, match.start(), match.end(), left, right, clipped))
    return found


def _reason(error: BaseException) -> str:
    return str(error).strip() or type(error).__name__


def _targets(quote: str, edges: Iterable[PathStep]) -> tuple[list[str], str]:
    """Rules cited inside `quote`, by the citation text stored on each edge."""
    pids: dict[str, None] = {}
    citations: dict[str, None] = {}
    for edge in edges:
        citation = getattr(edge, "citation", "") or ""
        if citation and citation in quote:
            pids.setdefault(edge.to_pid)
            citations.setdefault(citation)
    return list(pids), "; ".join(citations)


def _read(backend: GraphBackend, call: str, pids: Sequence[str]) -> list[PathStep]:
    if not pids:
        return []
    with label_reads(subject="the rules in the checklist"):
        return getattr(backend, call)(list(pids), ("REFERS_TO",))


def build(
    pids: Sequence[str],
    *,
    passages: Mapping[str, Passage],
    backend: Callable[[], GraphBackend] | None = None,
    trust_graph: Callable[[], Any] | None = None,
    trust_lock: Any = None,
) -> Conditions:
    """The review checklist for `pids`.

    `backend` returns the graph that gives the citation links. Without it, or when
    the read fails, only the input rules are scanned and a warning says so.
    `trust_graph` gives stored obligations for the input rules. It is only read.
    """
    order = list(dict.fromkeys(pids))
    result = Conditions(pids=order)
    known = [pid for pid in order if pid in passages]

    graph: GraphBackend | None = None
    outgoing: list[PathStep] = []
    incoming: list[PathStep] = []
    if backend is None:
        result.warnings.append("Graph not configured: only the given rules were checked.")
    else:
        try:
            graph = backend()
            with capture_reads():
                outgoing = _read(graph, "out_edges", known)
                incoming = _read(graph, "in_edges", known)
            result.graph_checked = True
        except Exception as error:  # noqa: BLE001 - down, timeout or driver error
            graph = None
            result.warnings.append(
                f"Graph unavailable ({_reason(error)}): only the given rules were checked, "
                "and no quote is linked to a cited rule."
            )

    # Scan plan: the input rules first, then linked rules, at most MAX_NEIGHBOURS per
    # input rule in each direction.
    plan: list[tuple[str, str, Direction]] = [(pid, pid, "self") for pid in known]
    planned = set(known)
    skipped: set[str] = set()
    for origin in known:
        for direction, linked in (
            ("incoming", {e.from_pid for e in incoming if e.to_pid == origin}),
            ("outgoing", {e.to_pid for e in outgoing if e.from_pid == origin}),
        ):
            linked.discard(origin)
            readable = sorted(pid for pid in linked if pid in passages)
            for pid in readable[:MAX_NEIGHBOURS]:
                plan.append((origin, pid, direction))
                planned.add(pid)
            skipped.update(set(linked) - set(readable[:MAX_NEIGHBOURS]))
    skipped -= planned

    # What the linked rules cite, so a quote in them can name its own target.
    cites: dict[str, list[PathStep]] = {}
    for edge in outgoing:
        cites.setdefault(edge.from_pid, []).append(edge)
    others = [pid for pid in dict.fromkeys(source for _, source, _ in plan) if pid not in known]
    if graph is not None and others:
        try:
            with capture_reads():
                for edge in _read(graph, "out_edges", others):
                    cites.setdefault(edge.from_pid, []).append(edge)
        except Exception as error:  # noqa: BLE001
            result.warnings.append(
                f"Links of nearby rules could not be read ({_reason(error)}): their "
                "quotes are matched only against the citation of the given rule."
            )
            for edge in incoming:
                cites.setdefault(edge.from_pid, []).append(edge)

    by_span: dict[tuple[str, int, int], Condition] = {}
    scanned: dict[str, None] = {}
    for origin, source, direction in plan:
        scanned.setdefault(source)
        passage = passages[source]
        text = passage.text
        for cue, cue_start, cue_end, start, end, clipped in find_cues(text):
            quote = text[start:end]
            cited, citation = _targets(quote, cites.get(source, []))
            if direction == "incoming" and origin not in cited:
                # Keep a phrase in a citing rule only when its clause names the input rule.
                continue
            key = (source, start, end)
            if key in by_span:
                item = by_span[key]
                if origin != item.origin_pid and origin not in item.also_for:
                    item.also_for.append(origin)
                continue
            target = cited[0] if len(cited) == 1 else None
            by_span[key] = Condition(
                origin_pid=origin,
                source_pid=source,
                rule_label=rule_label(passage, source),
                direction=direction,
                cue=cue,
                quote=quote,
                start=start,
                end=end,
                target_pid=target,
                target_label=rule_label(passages.get(target), target) if target else "",
                target_pids=cited,
                citation=citation,
                cue_start=cue_start,
                cue_end=cue_end,
                negation=bool(_NEGATION.search(quote)),
                clipped=clipped,
            )

    result.items = list(by_span.values())
    result.checked_pids = list(scanned)
    result.checked = len(scanned)
    result.skipped = len(skipped)
    if skipped:
        result.warnings.append(
            f"{len(skipped)} linked rule(s) were not checked: over the limit of "
            f"{MAX_NEIGHBOURS} per rule in each direction, or not in the corpus."
        )
    if not result.items:
        result.message = NO_MATCH

    if trust_graph is not None and known:
        from niyam.trust.impact import stored_obligations

        try:
            with trust_lock or nullcontext():
                found = stored_obligations(trust_graph(), known)
            result.obligations = found
            result.obligations_status = "stored" if found else "none stored"
        except Exception as error:  # noqa: BLE001 - store missing or unreachable
            result.obligations_status = "unavailable"
            result.warnings.append(f"Stored obligations could not be read ({_reason(error)}).")
    return result
