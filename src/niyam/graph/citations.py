"""Parse references and look up their addresses in the corpus alone."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from niyam.graph.aliases import ALIASES
from niyam.types import Passage, PathStep

_NAMES = {name.casefold(): doc for doc, names in ALIASES.items() for name in names}
_ALIAS = "|".join(map(re.escape, sorted(_NAMES, key=len, reverse=True)))
_KIND = r"rule|section|subsection|chapter|part|paragraph|article|schedule|appendix"
_CLAUSE = r"\((?:\d+[a-z]?|[a-z]|[ivx]{2,5})\)"
_NUMBER = rf"(?:A?\d+[a-z]?(?:\.\d+[a-z]?)*(?:\.?{_CLAUSE})*|(?:{_CLAUSE})+)"
_START = re.compile(
    rf"\b(?:(?:the\s+)?(?P<pre>{_ALIAS})\b\)?(?:\s+Rulebook)?\s+)?"
    rf"(?:(?P<kind>{_KIND})s?\s+|(?=A?\d+\.\d+\.\d+))"
    rf"(?P<num>{_NUMBER})(?!\w)",
    re.I,
)
_SHORT = re.compile(rf"\b(?P<pre>{_ALIAS})\s+(?P<num>{_NUMBER})(?!\w)", re.I)
_MORE = re.compile(
    rf"\s*(?P<join>,\s*(?:(?:and|or)\s+)?|(?:and|or|to|through)\s+|[-–]\s*)"
    rf"(?P<num>{_NUMBER})(?!\w)",
    re.I,
)
_SUFFIX = re.compile(rf"\s+(?:of|in|under)\s+(?:the\s+)?({_ALIAS})\b(?:\s+Rulebook)?", re.I)
_BOOK = re.compile(rf"\b(?:the\s+)?({_ALIAS})\s+Rulebook\b", re.I)


class Edge(PathStep):
    citation: str = ""
    resolver: str = "rule"
    confidence: float = 1.0


@dataclass(frozen=True)
class Mention:
    kind: str
    number: str
    document: int | None
    citation: str
    evidence: str


def _range(first: str, last: str) -> Iterator[str]:
    left, right = re.fullmatch(r"(.*?)(\d+)", first), re.fullmatch(r"(.*?)(\d+)", last)
    if left and right and left[1] == right[1] and 1 < int(right[2]) - int(left[2]) <= 100:
        for i in range(int(left[2]) + 1, int(right[2])):
            yield f"{left[1]}{i}"


def mentions(text: str) -> Iterator[Mention]:
    """Keep the original phrase even when a range implies an intermediate number."""
    end = 0
    matches = [m for pattern in (_START, _SHORT, _BOOK) for m in pattern.finditer(text)]
    for match in sorted(matches, key=lambda m: (m.start(), -m.end())):
        if match.start() < end:
            continue
        end = match.end()
        if match.re is _BOOK:
            yield Mention("book", "", _NAMES[match[1].casefold()], match[0], match[0])
            continue
        kind = (match.groupdict().get("kind") or "rule").lower()
        numbers = [match["num"]]
        while more := _MORE.match(text, end):
            num = more["num"]
            if more["join"].strip().lower() in ("to", "through", "-", "–"):
                numbers.extend(_range(numbers[-1], num))
            if num.startswith("(") and not numbers[-1].startswith("("):
                num = re.sub(r"\([^()]+\)$", "", numbers[-1]) + num
            numbers.append(num)
            end = more.end()
        name = match["pre"]
        if suffix := _SUFFIX.match(text, end):
            name = suffix[1]
            end = suffix.end()
        citation = text[match.start() : end]
        evidence = text[max(0, match.start() - 45) : min(len(text), end + 45)].strip()
        for number in numbers:
            yield Mention(
                kind, number.lower(), _NAMES.get((name or "").casefold()), citation, evidence
            )


def address(raw: str) -> str:
    """Strip enclosing part/chapter labels but keep schedule and appendix scope."""
    raw = re.sub(r"\s+", "", raw.lower()).strip(".")
    raw = re.sub(r"^(\d+)\)$", r"\1", raw)
    raw = re.sub(r"\.(?=\()", "", raw)
    raw = re.sub(r"^app\d+\.(?=a\d)", "", raw)
    return re.sub(r"^(schedule\d+\.)?(?:part\d+\.)?(?:chapter\d+\.)?", r"\1", raw)


class Resolver:
    def __init__(self, passages: list[Passage]):
        self.by_number = defaultdict(list)
        self.children = defaultdict(list)
        self.first = {}
        for p in passages:
            self.first.setdefault(p.document_id, p.pid)
            key = address(p.passage_id)
            self.by_number[p.document_id, key].append(p.pid)
            if "(" in key and "guidance" not in key:
                self.children[p.document_id, key.split("(")[0]].append(p.pid)

    def targets(self, p: Passage, m: Mention) -> tuple[list[str], float]:
        doc = m.document or p.document_id
        if m.kind == "book":
            return ([self.first[doc]] if doc in self.first else []), 0.5
        num = m.number.replace(".(", "(")
        local = address(p.passage_id).split(".guidance")[0]
        if num.startswith("("):
            # A letter inside a numbered paragraph often has no passage of its own.
            if num[1].isalpha() and re.search(r"\(\d+\)$", local):
                num = local + num
            else:
                num = local.split("(")[0] + num
        elif m.kind in ("part", "schedule"):
            num = m.kind + num
        elif m.kind == "appendix":
            num = "app" + num
        elif m.kind == "paragraph" and local.startswith("schedule"):
            num = local.split(".")[0] + "." + num
        elif m.kind == "chapter" and (doc, "chapter" + num) in self.by_number:
            num = "chapter" + num
        confidence = 1.0
        base = num.split("(")[0]
        if (
            (m.kind == "section" or (m.kind == "paragraph" and "(" in num))
            and not m.document
            and not m.number.startswith("(")
            and "." not in num
            and (doc, num) not in self.by_number
            and (doc, base) not in self.by_number
            and (doc, base) not in self.children
        ):
            doc, confidence = 17, 0.8
        while True:
            exact = self.by_number.get((doc, num), [])
            children = self.children.get((doc, num), [])
            if m.kind == "rule" and num.count(".") == 1 and not children:
                # Some rule numbers refer to a section. Include its opening provision.
                opening = self.by_number.get((doc, num + ".1"), []) or self.by_number.get(
                    (doc, num + ".1(1)"), []
                )
                if opening:
                    return exact + opening, 0.7
            if exact or children:
                # A section can have a short heading and separate substantive clauses.
                return exact + children, confidence if len(exact + children) == 1 else min(
                    confidence, 0.85
                )
            if "(" not in num:
                return [], 0.0
            num = num.rsplit("(", 1)[0]
            if (doc, num) in self.children:
                # An absent clause is not a reference to all of its siblings.
                return [], 0.0
            confidence = min(confidence, 0.9)

    def resolve(self, p: Passage) -> tuple[list[Edge], int, int]:
        edges = {}
        total = resolved = 0
        for m in mentions(p.text):
            total += 1
            targets, score = self.targets(p, m)
            resolved += bool(targets)
            for pid in targets:
                if pid != p.pid and (pid not in edges or score > edges[pid].confidence):
                    edges[pid] = Edge(
                        from_pid=p.pid,
                        to_pid=pid,
                        relation="REFERS_TO",
                        evidence=m.evidence,
                        citation=m.citation,
                        confidence=score,
                    )
        return list(edges.values()), total, resolved
