"""Find one limiting rule next to the top search results, before the answer is written.

This is an option on POST /ask (`check_exceptions`), off by default. It never changes
how a registered retriever ranks passages. It takes a finished retrieval, reads the
graph around the first three results, and may give one limiting passage the last
place in the evidence.

A candidate must be one of these, in this order of priority:

1. "cited by the anchor": the anchor cites one rule right after a conditional phrase,
   for example "Subject to Rule 6.2.1". The citation must name one rule only, and the
   edge must have full confidence.
2. "cites the anchor": another rule cites the anchor and says it limits it, for
   example "the timeframe in Rule 20.12.2 does not apply where ...".
3. "sibling clause": a clause of the same numbered rule, under the same parent, whose
   text names the anchor's clause in limiting words, for example "The requirement in
   (2) does not apply where ...". A shared parent alone is never enough, and neither
   is "Subject to (2), except where ...", which limits the sibling, not the anchor.

Ties go to the better-ranked anchor, then to the smaller passage id. Only explicit
graph edges are read. No REFERS_TO edge is invented: a candidate reached by an
incoming edge or as a sibling carries no walk path, and its provenance is kept in
the result instead.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from niyam.graph.backend import GraphBackend, label_reads
from niyam.types import Passage, PathStep, Retrieval, RetrievedPassage

# The search results the check starts from.
ANCHORS = 3
# The most neighbours the check reads texts for. More are reported as clipped.
MAX_SCAN = 60
# The origin given to a passage this check adds without a walk path.
ORIGIN = "exception_check"
# Shorter texts are headings, not rules.
MIN_TEXT = 40

LINK_OUT = "cited by the anchor"
LINK_IN = "cites the anchor"
LINK_SIBLING = "sibling clause"
_TIER = {LINK_OUT: 0, LINK_IN: 1, LINK_SIBLING: 2}

# A conditional phrase that ends right before a citation in the anchor.
_COND_BEFORE = re.compile(
    r"\b(subject to|except (?:where|as|in|under)|unless|provided that)"
    r"(?:\s+(?:the\s+)?(?:requirements?|provisions?|conditions?)\s+(?:of|in|under))?"
    r"(?:\s+the)?\s*$",
    re.I,
)
# Words before a citation, in another rule, that limit or override the cited rule.
_LIMIT_BEFORE = re.compile(
    r"\b(notwithstanding|exceptions? to|derogation from|"
    r"(?:is|are) not required to comply with|need not comply with|"
    r"(?:does|do|shall) not apply (?:to|in respect of))"
    r"(?:\s+(?:the\s+)?(?:requirements?|provisions?)\s+(?:of|in|under))?(?:\s+the)?\s*$",
    re.I,
)
# Words after a citation, in the same sentence, that switch the cited rule off.
_LIMIT_AFTER = re.compile(
    r"^[^.;]{0,80}?\b((?:does|do|shall|will) not apply|(?:is|are) not required|need not)\b",
    re.I,
)
_CLAUSE = re.compile(r"^(?P<stem>.+?)\.?(?P<clause>\([0-9a-z]+\))$", re.I)


@dataclass
class Candidate:
    pid: str
    anchor_pid: str
    anchor_rank: int
    link: str
    cue: str
    quote: str
    step: PathStep | None = None  # set only for an outgoing edge, which keeps its direction

    def key(self) -> tuple:
        return (_TIER[self.link], self.anchor_rank, self.pid)


@dataclass
class QualifierResult:
    """What the check did. The API returns it as `exception_check`."""

    status: str  # "added", "already_supplied", "not_run" or "none_found"
    anchor_pid: str | None = None
    candidate_pid: str | None = None
    reason: str = ""
    supplied_tag: int | None = None
    displaced_pid: str | None = None
    link: str = ""
    cue: str = ""
    quote: str = ""
    cited: bool | None = None
    candidates_checked: int = 0
    clipped: bool = False
    warnings: list[str] = field(default_factory=list)


def not_run(reason: str, warning: str | None = None) -> QualifierResult:
    return QualifierResult(status="not_run", reason=reason, warnings=[warning] if warning else [])


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind(".", 0, start), text.rfind(";", 0, start), text.rfind("\n", 0, start))
    stops = [i for i in (text.find(".", end), text.find(";", end)) if i >= 0]
    right = min(stops) + 1 if stops else len(text)
    return text[left + 1 : right].strip()


def _spans(text: str, needle: str):
    start = text.find(needle) if needle else -1
    while start >= 0:
        yield start, start + len(needle)
        start = text.find(needle, start + 1)


def _unique(edges: Sequence[PathStep]) -> Counter:
    """How many targets each (source, citation) pair resolved to."""
    return Counter((e.from_pid, getattr(e, "citation", "") or e.evidence) for e in edges)


def _precise(edge: PathStep, counts: Counter) -> bool:
    citation = getattr(edge, "citation", "") or ""
    confidence = float(getattr(edge, "confidence", 1.0))
    resolver = getattr(edge, "resolver", "rule")
    return (
        bool(citation)
        and resolver == "rule"
        and confidence >= 1.0
        and counts[(edge.from_pid, citation)] == 1
    )


def _outgoing(anchor: Passage, rank: int, edge: PathStep, counts: Counter) -> Candidate | None:
    if not _precise(edge, counts):
        return None
    for start, end in _spans(anchor.text, edge.citation):
        if match := _COND_BEFORE.search(anchor.text[max(0, start - 80) : start]):
            return Candidate(
                pid=edge.to_pid,
                anchor_pid=anchor.pid,
                anchor_rank=rank,
                link=LINK_OUT,
                cue=match[1],
                quote=_sentence(anchor.text, start, end),
                step=edge,
            )
    return None


def _incoming(source: Passage, anchor: Passage, rank: int, edge: PathStep, counts: Counter):
    if not _precise(edge, counts):
        return None
    for start, end in _spans(source.text, edge.citation):
        match = _LIMIT_BEFORE.search(source.text[max(0, start - 80) : start])
        match = match or _LIMIT_AFTER.search(source.text[end:])
        if match:
            return Candidate(
                pid=source.pid,
                anchor_pid=anchor.pid,
                anchor_rank=rank,
                link=LINK_IN,
                cue=match[1],
                quote=_sentence(source.text, start, end),
            )
    return None


def _sibling(sibling: Passage, anchor: Passage, rank: int) -> Candidate | None:
    """A clause of the same rule whose text names the anchor's clause in limiting words."""
    mine, theirs = _CLAUSE.match(anchor.passage_id), _CLAUSE.match(sibling.passage_id)
    if not mine or not theirs or sibling.document_id != anchor.document_id:
        return None
    if mine["stem"].lower() != theirs["stem"].lower() or sibling.pid == anchor.pid:
        return None
    clause = re.escape(mine["clause"])
    named = re.compile(rf"(?:(?<![\w.)])|{re.escape(mine['stem'])}\.?){clause}", re.I)
    for match in named.finditer(sibling.text):
        # The limiting words must be about the anchor's clause, for example
        # "(2) does not apply". "Subject to (2), except where ..." limits the sibling.
        start, end = match.start(), match.end()
        cue = _LIMIT_BEFORE.search(sibling.text[max(0, start - 80) : start])
        cue = cue or _LIMIT_AFTER.search(sibling.text[end:])
        if cue:
            return Candidate(
                pid=sibling.pid,
                anchor_pid=anchor.pid,
                anchor_rank=rank,
                link=LINK_SIBLING,
                cue=cue[1],
                quote=_sentence(sibling.text, start, end),
            )
    return None


def _usable(passage: Passage | None) -> bool:
    return (
        passage is not None
        and len(passage.text.strip()) >= MIN_TEXT
        and "guidance" not in passage.passage_id.lower()
    )


def find_candidates(
    anchors: Sequence[str], backend: GraphBackend, passages: Mapping[str, Passage]
) -> tuple[list[Candidate], int, bool]:
    """Every limiting neighbour of the anchors, best first, the count checked and clipping.

    Three batched reads: outgoing citations and parents, incoming citations, and the
    children of parents that are passages. Document parents are skipped.
    """
    rank = {pid: i for i, pid in enumerate(anchors, 1)}
    with label_reads("exception check: citations and parents of the top results"):
        out = backend.out_edges(list(rank), ("REFERS_TO", "PART_OF"))
    with label_reads("exception check: rules that cite the top results"):
        incoming = backend.in_edges(list(rank), ("REFERS_TO",))
    parents: dict[str, list[str]] = {}
    for edge in out:
        if edge.relation == "PART_OF" and edge.from_pid in rank and edge.to_pid in passages:
            parents.setdefault(edge.to_pid, []).append(edge.from_pid)
    children = []
    if parents:
        with label_reads("exception check: clauses under the same parents"):
            children = backend.in_edges(list(parents), ("PART_OF",))

    checks: list[tuple] = []
    counts = _unique([e for e in out if e.relation == "REFERS_TO"])
    for edge in out:
        if edge.relation == "REFERS_TO" and edge.from_pid in rank:
            checks.append((rank[edge.from_pid], edge.to_pid, "out", edge))
    for edge in incoming:
        if edge.to_pid in rank:
            checks.append((rank[edge.to_pid], edge.from_pid, "in", edge))
    for edge in children:
        for anchor in parents.get(edge.to_pid, []):
            checks.append((rank[anchor], edge.from_pid, "sibling", edge))
    checks.sort(key=lambda c: (c[0], c[1], c[2]))
    clipped = len(checks) > MAX_SCAN
    checks = checks[:MAX_SCAN]

    # Whether an incoming citation names one rule only needs every edge from its source.
    in_counts = _unique(incoming)
    found: dict[str, Candidate] = {}
    for anchor_rank, other, kind, edge in checks:
        anchor = passages.get(anchors[anchor_rank - 1])
        candidate_passage = passages.get(other)
        if anchor is None or other == anchor.pid or not _usable(candidate_passage):
            continue
        if kind == "out":
            candidate = _outgoing(anchor, anchor_rank, edge, counts)
        elif kind == "in":
            candidate = _incoming(candidate_passage, anchor, anchor_rank, edge, in_counts)
        else:
            candidate = _sibling(candidate_passage, anchor, anchor_rank)
        if candidate and (other not in found or candidate.key() < found[other].key()):
            found[other] = candidate
    return sorted(found.values(), key=Candidate.key), len(checks), clipped


def _required(item: RetrievedPassage, others: Sequence[RetrievedPassage]) -> bool:
    """Whether another passage in the evidence was reached through this one."""
    pid = item.passage.pid
    return any(
        pid in (step.from_pid, step.to_pid)
        for other in others
        if other.passage.pid != pid
        for step in other.path
    )


def apply_check(
    retrieval: Retrieval,
    backend: GraphBackend,
    passages: Mapping[str, Passage],
    k: int,
) -> tuple[Retrieval, QualifierResult]:
    """Return the evidence to answer from, and what the check did.

    When nothing is added, the retrieval comes back unchanged (the same object).
    A failed graph read is not caught here: the caller keeps the original evidence.
    """
    first: dict[str, RetrievedPassage] = {}
    for rp in retrieval.passages:
        first.setdefault(rp.passage.pid, rp)
    unique = list(first.values())
    anchors = [rp.passage.pid for rp in unique[:ANCHORS]]
    if not anchors:
        return retrieval, QualifierResult(status="none_found", reason="no search results")
    candidates, checked, clipped = find_candidates(anchors, backend, passages)
    result = QualifierResult(status="none_found", candidates_checked=checked, clipped=clipped)
    if clipped:
        result.warnings.append(f"checked the first {MAX_SCAN} neighbours of the top results")
    if not candidates:
        result.reason = (
            f"no limiting rule found among {checked} neighbours of the top {len(anchors)} results"
        )
        return retrieval, result

    best = candidates[0]
    result.anchor_pid, result.candidate_pid = best.anchor_pid, best.pid
    result.link, result.cue, result.quote = best.link, best.cue, best.quote
    tags = {rp.passage.pid: i for i, rp in enumerate(unique, 1)}
    anchor_tag = tags[best.anchor_pid]
    if best.pid in tags:
        result.status = "already_supplied"
        result.supplied_tag = tags[best.pid]
        result.reason = (
            f"[P{tags[best.pid]}] ({best.link}, '{best.cue}') was already in the evidence "
            f"with its anchor [P{anchor_tag}]"
        )
        return retrieval, result

    kept = unique
    if len(unique) >= k:
        last = unique[k - 1]
        if k <= ANCHORS or _required(last, unique[:k]):
            result.status = "not_run"
            result.reason = (
                f"found a limiting rule ({best.link}, '{best.cue}'), but the last place holds "
                "a passage another result was reached through, so no swap was made"
            )
            return retrieval, result
        kept = unique[: k - 1]
        result.displaced_pid = last.passage.pid
    added = RetrievedPassage(
        passage=passages[best.pid],
        score=0.0,
        rank=len(kept) + 1,
        # An outgoing edge keeps its true direction. Other links get no path, so no
        # label can say a rule cites itself.
        origin=best.step.relation if best.step else ORIGIN,
        path=[best.step] if best.step else [],
    )
    rebuilt = [rp.model_copy(update={"rank": i}) for i, rp in enumerate(kept, 1)] + [added]
    result.status = "added"
    result.supplied_tag = len(rebuilt)
    result.reason = f"added as [P{len(rebuilt)}]: {best.link} [P{anchor_tag}] with '{best.cue}'"
    if result.displaced_pid:
        result.reason += f"; it took the place of {result.displaced_pid}"
    meta = dict(retrieval.meta)
    meta["exception_check"] = {
        "added": best.pid,
        "displaced": result.displaced_pid,
        "baseline_pids": [rp.passage.pid for rp in retrieval.passages],
    }
    return retrieval.model_copy(update={"passages": rebuilt, "meta": meta}), result
