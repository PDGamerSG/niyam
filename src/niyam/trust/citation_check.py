"""Checks on an answer's citations, with no model call.

Two checks run on an answer that cites passages as [P1], [P2][P4] or [P1, P3]:

1. SelfGraph's `check_citations`. The [Pn] tags become the [n] form it expects and
   each cited passage becomes a numbered evidence record. It reports tags that point
   at no passage, sentences with no tag, and cited sentences with a name or number
   that none of their cited passages hold.
2. A strict figure check. SelfGraph 0.3.0 splits numbers at the decimal point, so it
   accepts "1.25%" against a passage that says "25.1%". This check keeps numbers,
   percentages, time periods ("13 months", "thirty days") and dotted rule numbers
   ("Rule 19.17.1") whole, and reports each one that no cited passage contains.

`check_answer` is a pure function. The /ask route can call it on the answer text and
the retrieval the answer was written from.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation

from selfgraph import check_citations

from niyam.trust.models import CitationCheck, UnsupportedFigure, UnsupportedSentence
from niyam.types import Passage, Retrieval

_P_TAG = re.compile(r"\[\s*P\s*\d+(?:\s*,\s*P?\s*\d+)*\s*\]", re.I)
_ANY_TAG = re.compile(r"\[\s*P?\s*\d+(?:\s*,\s*P?\s*\d+)*\s*\]", re.I)

_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90,
}  # fmt: skip
_NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"
_WORD = "|".join(sorted(_WORDS, key=len, reverse=True))
_UNIT = (
    r"(?:business|working|calendar)\s+days?|days?|weeks?|calendar\s+months?|months?|years?"
    r"|hours?|minutes?"
)
_PERIOD = re.compile(
    rf"\b(?P<num>{_NUM}|{_WORD})(?:\s*\(\s*\d+\s*\))?[\s-]+(?P<unit>{_UNIT})\b", re.I
)
_PERCENT = re.compile(rf"(?<![\w.])(?P<num>{_NUM})\s*(?:%|per\s?cent\b|percent\b)", re.I)
_KIND = r"rules?|sections?|chapters?|paragraphs?|articles?|parts?|schedules?|appendix"
_RULE = re.compile(
    rf"\b(?:(?:{_KIND})\s+(?P<a>A?\d+(?:\.\d+)+[a-z]?(?:\.?\([0-9a-z]+\))*)"
    rf"|(?P<b>A?\d+(?:\.\d+){{2,}}[a-z]?(?:\.?\([0-9a-z]+\))*))",
    re.I,
)
_PLAIN = re.compile(rf"(?<![\w.,]){_NUM}(?![\w]|[.,]\d)")
_LIST_MARK = re.compile(r"^\s*\d+[.)]\s", re.M)
# SelfGraph checks every capitalized word. These are capitalized for grammar, not
# because they name something: words that open a sentence, and the labels of rule
# references, whose numbers the strict check covers.
_STARTERS = frozenset(
    "a an and as at before by during except for from however if in it its no not on once "
    "only or otherwise provided save since so subject such that the then there therefore "
    "these this those to under unless until upon when where whether which while who with "
    "within without yes".split()
)
_LABELS = frozenset(
    "rule rules section sections chapter chapters paragraph paragraphs article articles "
    "part parts schedule schedules appendix".split()
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=\S)|\n+")


def _number(raw: str) -> str:
    raw = raw.strip().lower()
    if raw in _WORDS:
        return str(_WORDS[raw])
    raw = raw.replace(",", "")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return raw
    text = format(value.normalize(), "f")
    return text


def _unit(raw: str) -> str:
    unit = re.sub(r"\s+", " ", raw.lower())
    return unit[:-1] if unit.endswith("s") else unit


def _rule(raw: str) -> str:
    rule = re.sub(r"\s+", "", raw.lower()).strip(".")
    return re.sub(r"\.(?=\()", "", rule)


def figures(text: str) -> list[tuple[str, str, str]]:
    """Figures in `text` as (kind, normalized value, text as written), in order.

    Periods, then percentages, then rule numbers are taken first, and the plain
    numbers are read from what is left, so "13 months" is one period and not also
    the number 13.
    """
    text = _ANY_TAG.sub(" ", text)
    text = _LIST_MARK.sub(lambda m: " " * len(m.group(0)), text)
    found: list[tuple[int, str, str, str]] = []
    blank = list(text)

    def take(match: re.Match, kind: str, value: str) -> None:
        found.append((match.start(), kind, value, match.group(0)))
        for i in range(match.start(), match.end()):
            blank[i] = " "

    for m in _PERIOD.finditer(text):
        take(m, "period", f"{_number(m['num'])} {_unit(m['unit'])}")
    for m in _PERCENT.finditer("".join(blank)):
        take(m, "percentage", _number(m["num"]) + "%")
    for m in _RULE.finditer("".join(blank)):
        take(m, "rule", _rule(m["a"] or m["b"]))
    for m in _PLAIN.finditer("".join(blank)):
        take(m, "number", _number(m.group(0)))
    return [(kind, value, raw) for _, kind, value, raw in sorted(found)]


class _Haystack:
    """Every figure the cited passages hold, by kind."""

    def __init__(self, passages: Sequence[Passage]):
        self.values: dict[str, set[str]] = {"period": set(), "percentage": set(), "rule": set()}
        self.numbers: set[str] = set()
        for p in passages:
            self.values["rule"].add(_rule(p.passage_id))
            for kind, value, _ in figures(p.text):
                if kind == "number":
                    self.numbers.add(value)
                else:
                    self.values[kind].add(value)
                    if kind in ("period", "percentage"):
                        self.numbers.add(value.split(" ")[0].rstrip("%"))
            for m in _PLAIN.finditer(p.text):
                self.numbers.add(_number(m.group(0)))

    def holds(self, kind: str, value: str) -> bool:
        if kind == "number":
            return value in self.numbers
        if kind != "rule":
            return value in self.values[kind]
        base = value.split("(")[0]
        return any(
            rule == value
            or rule.startswith((value + ".", value + "("))
            or rule.split("(")[0] == base
            for rule in self.values["rule"]
        )


def numbered(answer: str) -> str:
    """Turn [P1], [P1][P3] and [P1, P3] into the [1] and [1, 3] form SelfGraph reads."""
    return _P_TAG.sub(lambda m: "[" + ", ".join(re.findall(r"\d+", m.group(0))) + "]", answer)


def _tagged(sentence: str) -> str:
    """Back from [1, 3] to [P1, P3], for reporting a sentence as the answer wrote it."""
    return re.sub(
        r"\[\s*(\d+(?:\s*,\s*\d+)*)\s*\]",
        lambda m: "[" + ", ".join("P" + n for n in re.findall(r"\d+", m.group(1))) + "]",
        sentence,
    )


def _grammar(term: str, sentence: str) -> bool:
    """True for a capitalized word that names nothing: a label or a sentence opener."""
    word = term.lower()
    if word in _LABELS:
        return True
    first = re.match(r"\W*(\w+)", sentence)
    return bool(first) and first.group(1) == term and word in _STARTERS


def _numbering(
    cited: Retrieval | Sequence[Passage] | Mapping[int, Passage],
) -> dict[int, Passage]:
    if isinstance(cited, Retrieval):
        return {i: rp.passage for i, rp in enumerate(cited.passages, start=1)}
    if isinstance(cited, Mapping):
        return dict(cited)
    return dict(enumerate(cited, start=1))


def _sentences(answer: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(answer) if s and s.strip()]


def check_answer(
    answer: str, retrieval: Retrieval | Sequence[Passage] | Mapping[int, Passage]
) -> CitationCheck:
    """Check an answer against the passages its [Pn] tags point at.

    `retrieval` numbers the passages: a `Retrieval` or a list as P1, P2, ... in order,
    or a mapping from the number to the passage.
    """
    by_number = _numbering(retrieval)
    evidence = [
        {"n": n, "text": f"document {p.document_id}, passage {p.passage_id}\n{p.text}"}
        for n, p in sorted(by_number.items())
    ]
    report = check_citations(numbered(answer), evidence)

    tagged = {int(n) for tag in _P_TAG.findall(answer) for n in re.findall(r"\d+", tag)}
    cited = [by_number[n] for n in sorted(tagged) if n in by_number] or list(by_number.values())
    haystack = _Haystack(cited)
    unsupported_figures = []
    seen: set[tuple[str, str]] = set()
    for sentence in _sentences(answer):
        for kind, value, raw in figures(sentence):
            if (kind, value) in seen or haystack.holds(kind, value):
                continue
            seen.add((kind, value))
            unsupported_figures.append(
                UnsupportedFigure(figure=raw.strip(), kind=kind, sentence=sentence)
            )

    unsupported = []
    for item in report.unsupported:
        missing = [term for term in item.missing if not _grammar(term, item.sentence)]
        if missing:
            unsupported.append(
                UnsupportedSentence(
                    sentence=_tagged(item.sentence),
                    cited=[f"P{n}" for n in item.cited],
                    missing=missing,
                )
            )
    unknown = [f"P{n}" for n in report.unknown]
    # An answer that cites nothing at all cannot be traced, so it does not pass.
    # A single uncited sentence inside a cited answer is reported but tolerated.
    cites_something = bool(_ANY_TAG.search(answer))
    return CitationCheck(
        ok=cites_something and not (unsupported or unknown or unsupported_figures),
        selfgraph_ok=report.ok,
        unsupported_sentences=unsupported,
        unknown_citations=unknown,
        uncited_sentences=[_tagged(s) for s in report.uncited],
        unsupported_figures=unsupported_figures,
    )
