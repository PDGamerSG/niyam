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

Before both checks the answer is cleaned the way a reader sees it: Markdown marks,
bullets and list numbers are taken off, tags that point into a passage, such as
[P4(b)], [P2a] or [P4, Rule 19.2.8], become plain [P4] and [P2] tags, and the items
of a list take the tags of the line that introduces them ("... the following [P4]:").
Headings, sentences about what the passages say or lack, and sentences that only
repeat the question are not claims, so they are not checked for support.

The result has a `level`. "fail": a figure, a cited sentence or a tag is not backed
by the passages, or the answer cites nothing. "review": only softer findings, listed
under `warnings`. "pass": nothing was found. `ok` is false only on "fail".

`check_answer` is a pure function. The /ask route can call it on the answer text and
the retrieval the answer was written from.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field
from selfgraph import check_citations
from selfgraph.terms import stem

from niyam.graph.aliases import ALIASES
from niyam.trust.models import CitationCheck, UnsupportedFigure, UnsupportedSentence
from niyam.types import Passage, Retrieval

_P_TAG = re.compile(r"\[\s*P\s*\d+(?:\s*,\s*P?\s*\d+)*\s*\]", re.I)
_ANY_TAG = re.compile(r"\[\s*P?\s*\d+(?:\s*,\s*P?\s*\d+)*\s*\]", re.I)
# A tag that points into a passage: [P4(b)], [P2a], [P1(b), P2(c)], [P4, Rule 19.2.8],
# [P3 guidance]. It opens with a P number; the rest names a part of the passage.
_LONG_TAG = re.compile(r"\[\s*P\s*\d+(?![\d.])[^\[\]\n]{0,80}\]", re.I)
_TAG_NUMBER = re.compile(r"(?<![A-Za-z])P\s*(\d+)", re.I)
# "P3" written in a sentence names a passage, not a person or a rule.
_P_NAME = re.compile(r"^P\d+$")
_P_MENTION = re.compile(r"(?<![\w\[])P(\d{1,3})\b")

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
    rf"\b(?P<num>{_NUM}|{_WORD})(?:\s*\(\s*\d+\s*\))?[\s-]+(?P<unit>{_UNIT})(?:ly)?\b", re.I
)
_PERCENT = re.compile(rf"(?<![\w.])(?P<num>{_NUM})\s*(?:%|per\s?cent\b|percent\b)", re.I)
_KIND = r"rules?|sections?|chapters?|paragraphs?|articles?|parts?|schedules?|appendix"
_RULE = re.compile(
    rf"\b(?:(?:{_KIND})\s+(?P<a>A?\d+(?:\.\d+)+[a-z]?(?:\.?\([0-9a-z]+\))*)"
    rf"|(?P<b>A?\d+(?:\.\d+){{2,}}[a-z]?(?:\.?\([0-9a-z]+\))*))",
    re.I,
)
_PLAIN = re.compile(rf"(?<![\w.,]){_NUM}(?![\w]|[.,]\w)")
_LIST_MARK = re.compile(r"^\s*\d+[.)]\s", re.M)
# Numbers that order the answer itself ("Step 2", "steps 2 and 3", "Case 1", "point 1")
# or name a passage ("Passage 10"). They are its structure, not a figure.
_STRUCTURE = re.compile(
    r"\b(?:steps?|stages?|cases?|options?|points?|scenarios?|examples?|passages?|items?"
    r"|features?|factors?|limbs?|elements?)\s+\d+(?:\s*(?:,|and|or|to|-|–)\s*\d+)*\b"
    r"|(?:^|(?<=[\s:;,]))\(\d{1,2}\)(?=\s)",
    re.I,
)
# A made-up example ("For example, an instrument with an ADT of 30 million ...").
# Its amounts are the answer's own, which no passage holds, so a plain number there
# that no passage holds is a warning, not a failure. Rule numbers, periods and
# percentages are still checked strictly, and so are sums outside an example.
_WORKED = re.compile(
    r"\b(?:for\s+example|for\s+instance|worked\s+example|suppose|assuming)\b"
    r"|\be\.g\.|\bexample\s*:",
    re.I,
)

# Where a line starts: a Markdown heading or quote mark, then bullets and list numbers
# such as "-", "3.", "(b)" or "iv)".
_ITEM = r"(?:[-*•+]|\d{1,3}[.)]|\(?[a-z]\)|\(?[ivx]{1,5}\))\s+"
_LEAD = re.compile(rf"^\s*(?:#{{1,6}}\s+|>\s*)?(?:{_ITEM})*")
_IS_ITEM = re.compile(rf"^\s*(?:>\s*)?{_ITEM}")
_BOLD = re.compile(r"\*\*|__")
_LEAD_BOLD = re.compile(r"^\s*(?:\*\*|__)(.+?)(?:\*\*|__)")
_EMPHASIS = re.compile(r"(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*])|`")

# SelfGraph checks every capitalized word. These are capitalized for grammar, not
# because they name something: the labels of rule references, whose numbers the
# strict check covers. A capitalized word that only opens a sentence, a clause or a
# heading is handled by place, see `_excused`.
_LABELS = frozenset(
    "rule rules section sections chapter chapters paragraph paragraphs article articles "
    "part parts schedule schedules appendix step steps".split()
)
# Every passage of the corpus is a rule of the Abu Dhabi Global Market, whose
# regulator is the FSRA ("the Regulator" in the rulebooks). An answer may name them,
# or the short name of a rulebook ("COBS 17.2.2", "MKT Rule 4.3.1", "APP 7"), where
# its cited passage does not.
_CONTEXT = frozenset(
    ["adgm", "fsra", "regulator", "app"]
    + [names[0].lower() for names in ALIASES.values() if names[0].isupper()]
)
_CONTEXT_PHRASES = re.compile(
    r"\bAbu\s+Dhabi(?:\s+Global\s+Market)?\b|\bFinancial\s+Services\s+Regulatory\s+Authority\b"
)
# Small words an acronym leaves out: "Abu Dhabi Global Market" is ADGM.
_CONNECTORS = frozenset("of and for the in on to a an &".split())
_DEFINED = re.compile(r"\(\s*[\"“]?([A-Za-z][A-Za-z0-9]{1,9})s?[\"”]?\s*\)")
# A sentence that says what the passages do not contain. It is not a claim about a
# rule, so it is not checked for support.
_SOURCES = r"(?:passages?|sources?|excerpts?|context|extracts?|materials?|texts?)"
_GAP = re.compile(
    r"^\s*INSUFFICIENT\b"
    rf"|\b{_SOURCES}\b[^.]{{0,80}}?\b(?:do|does|did|is|are|was|were|can)\s*(?:not|n't)\b"
    r"|\bnot\s+(?:in|shown\s+in|included\s+in|among|covered\s+by|part\s+of|provided\s+in|"
    r"given\s+in|set\s+out\s+in|reproduced\s+in|found\s+in|stated\s+in|confirmed\s+by)\s+"
    rf"(?:the\s+|these\s+)?(?:retrieved\s+|provided\s+|cited\s+)?{_SOURCES}\b"
    rf"|\b(?:no|none\s+of\s+the)\s+(?:retrieved\s+|provided\s+|cited\s+)?{_SOURCES}\b",
    re.I,
)
_ABOUT_SOURCES = re.compile(
    r"\b(?:the|these|those|both|two|three|retrieved|provided|cited|other)\s+passages?\b", re.I
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=\S)|\n+")
_STOP = frozenset(
    "a an and are as at be been but by can for from has have if in into is it its may must "
    "no not of on or shall should so such than that the their then there these this those "
    "to under was were what when where whether which while who will with within without "
    "would does do any all each".split()
)
# A cited sentence whose words are at least this share in its cited passages is backed
# by them. A capitalized term they lack is then a warning, not a failure, when another
# retrieved passage or the question holds it.
_BACKED = 0.6
# An untagged sentence whose words are at least this share in the question repeats it.
_REPEATS = 0.8

Level = Literal["pass", "review", "fail"]
WarningKind = Literal["uncited", "sources", "name", "example"]


class CheckWarning(BaseModel):
    """A finding that is probably not an error but that a reader may want to look at.

    - uncited: a sentence with no tag.
    - sources: a sentence about what the passages say or do not say.
    - name: a cited sentence that its passages back, except for capitalized terms
      they do not hold but another retrieved passage or the question does.
    - example: a plain number in a made-up example that no cited passage holds.
    """

    kind: WarningKind
    sentence: str
    terms: list[str] = Field(default_factory=list)


class AnswerCheck(CitationCheck):
    """The check, with a verdict a reader can act on. See the module notes."""

    level: Level = "pass"
    warnings: list[CheckWarning] = Field(default_factory=list)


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
    text = _LONG_TAG.sub(lambda m: " " * len(m.group(0)), text)
    text = _ANY_TAG.sub(lambda m: " " * len(m.group(0)), text)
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
        self.table_percent = any("(%)" in p.text for p in passages)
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
        if kind == "period":
            # "5 days" is backed by "5 business days": the answer is less precise, not
            # wrong. "5 business days" is not backed by "5 days".
            if value in self.values[kind]:
                return True
            number, *qualifier, unit = value.split(" ")
            return not qualifier and any(
                held.split(" ")[0] == number and held.split(" ")[-1] == unit
                for held in self.values[kind]
            )
        if kind == "percentage":
            # A table may give "15" under a "(%)" column heading.
            return value in self.values[kind] or (
                self.table_percent and value.rstrip("%") in self.numbers
            )
        if kind != "rule":
            return value in self.values[kind]
        # "Rule 19.17.1(a)" is backed by a passage that holds "19.17.1(a)" or a part of
        # it, or by one that names "19.17.1" with no part. "19.17.1(b)" alone does not.
        base = value.split("(")[0]
        return any(
            rule == value or rule.startswith((value + ".", value + "(")) or rule == base
            for rule in self.values["rule"]
        )


def numbered(answer: str) -> str:
    """Turn [P1], [P1][P3] and [P1, P3] into the [1] and [1, 3] form SelfGraph reads."""
    return _P_TAG.sub(lambda m: "[" + ", ".join(re.findall(r"\d+", m.group(0))) + "]", answer)


def _short_tag(match: re.Match) -> str:
    numbers = dict.fromkeys(_TAG_NUMBER.findall(match.group(0)))
    return "[" + ", ".join(f"P{n}" for n in numbers) + "]"


def _tag_of(line: str) -> str:
    numbers = dict.fromkeys(n for tag in _P_TAG.findall(line) for n in re.findall(r"\d+", tag))
    return "[" + ", ".join(f"P{n}" for n in numbers) + "]" if numbers else ""


def _with_tag(line: str, tag: str) -> str:
    """Put `tag` at the end of each sentence of a list item that has no tag."""
    pieces = re.split(r"(?<=[.!?;])\s+", line)
    tagged = []
    for piece in pieces:
        if _ANY_TAG.search(piece) or not re.search(r"[^\W_]", piece):
            tagged.append(piece)
            continue
        end = re.search(r"[.!?;:,]+$", piece)
        cut = end.start() if end else len(piece)
        tagged.append(f"{piece[:cut]} {tag}{piece[cut:]}")
    return " ".join(tagged)


def prepare(answer: str) -> tuple[str, set[str]]:
    """The answer as a reader sees it, and its headings.

    Tags into a passage become plain tags ([P4(b)] is [P4]), Markdown bold, emphasis
    and code marks go, and each line loses its bullet or list number. List items with
    no tag take the tags of the line that introduces the list, when that line ends
    with a colon. A heading is a line that starts with "#", a line in bold, a bold
    lead-in ("**Scope.** The rule ...") or an untagged line that ends with a colon.
    """
    lines = []
    headings: set[str] = set()
    lead_tag = ""
    for raw in answer.splitlines():
        line = _LONG_TAG.sub(_short_tag, raw)
        item = bool(_IS_ITEM.match(_BOLD.sub("", line)))
        is_heading = raw.lstrip().startswith("#")
        line = _LEAD.sub("", line)
        lead = _LEAD_BOLD.match(line)
        if lead:
            headings.add(_key(lead.group(1)))
            is_heading = is_heading or not line[lead.end() :].strip(" .:")
        line = _LEAD.sub("", _EMPHASIS.sub("", _BOLD.sub("", line))).strip()
        if not line:
            lines.append(line)
            continue
        if item and lead_tag and not _ANY_TAG.search(line):
            line = _with_tag(line, lead_tag)
        elif not item:
            lead_tag = ""
        if line.endswith(":") and not _ANY_TAG.search(line):
            is_heading = True
        elif line.endswith(":"):
            lead_tag = _tag_of(line)
        if is_heading:
            headings.add(_key(line))
        lines.append(line)
    return "\n".join(lines), headings


def _key(text: str) -> str:
    text = _EMPHASIS.sub("", _BOLD.sub("", text))
    return re.sub(r"\s+", " ", text).strip(" .:;").lower()


def _tagged(sentence: str) -> str:
    """Back from [1, 3] to [P1, P3], for reporting a sentence as the answer wrote it."""
    return re.sub(
        r"\[\s*(\d+(?:\s*,\s*\d+)*)\s*\]",
        lambda m: "[" + ", ".join("P" + n for n in re.findall(r"\d+", m.group(1))) + "]",
        sentence,
    )


def _opens(before: str) -> bool:
    """True when the text before a word leaves it at the start of a sentence or clause."""
    before = before.rstrip(" \t*_\"'“‘(")
    return not before or before[-1] in ":;—–-([" or bool(re.search(r"\[[\d, ]+\]$", before))


def _excused(term: str, sentence: str) -> bool:
    """True for a capitalized word that names nothing the passages must hold.

    That is a reference label ("Rule"), a passage name ("P3"), the market or its
    regulator, or a word that is capitalized only by its place: every time it occurs
    it opens the sentence, a clause after a colon, semicolon, dash or bracket, or the
    short heading before the first colon ("Timing and scope: ..."). An acronym or a
    word in capitals is never excused by its place.
    """
    word = term.lower()
    if word in _LABELS or word in _CONTEXT or _P_NAME.match(term):
        return True
    if not term[:1].isupper() or term.isupper() or any(c.isdigit() for c in term):
        return False
    text = _CONTEXT_PHRASES.sub(lambda m: " " * len(m.group(0)), sentence)
    colon = text.find(":")
    label_end = colon if 0 <= colon and len(text[:colon].split()) <= 6 else -1
    places = [m.start() for m in re.finditer(rf"(?<!\w){re.escape(term)}(?!\w)", text)]
    return all(start < label_end or _opens(text[:start]) for start in places)


def _initials(text: str) -> list[tuple[str, bool]]:
    """Each word's first letter, and whether the word is capitalized."""
    words = re.findall(r"[A-Za-z][A-Za-z']*", text)
    return [(w[0].upper(), w[0].isupper()) for w in words if w.lower() not in _CONNECTORS]


def _spells(acronym: str, texts: Sequence[str]) -> bool:
    """True when capitalized words in one of `texts` spell the acronym ("RIE")."""
    for text in texts:
        letters = _initials(text)
        for i in range(len(letters) - len(acronym) + 1):
            window = letters[i : i + len(acronym)]
            if all(cap for _, cap in window) and "".join(c for c, _ in window) == acronym:
                return True
    return False


def _acronym_held(term: str, texts: Sequence[str]) -> bool:
    core = term[:-1] if term.endswith("s") and term[:-1].isupper() else term
    return 2 <= len(core) <= 6 and core.isalpha() and core.isupper() and _spells(core, texts)


def _defined(answer: str) -> set[str]:
    """Abbreviations the answer defines: "volume-weighted average price (VWAP)".

    The words before the brackets must start with the abbreviation's capital letters,
    in order. The words themselves are checked where they stand.
    """
    found = set()
    for m in _DEFINED.finditer(answer):
        short = m.group(1)
        capitals = "".join(c for c in short if c.isupper())
        if len(capitals) < 2:
            continue
        words = re.findall(r"[A-Za-z][A-Za-z']*", answer[: m.start()].replace("-", " "))
        initials = "".join(w[0].upper() for w in words if w.lower() not in _CONNECTORS)
        if initials.endswith(capitals):
            found.add(short)
    return found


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


def _content(text: str) -> set[str]:
    words = re.findall(r"[^\W\d_]{3,}", _ANY_TAG.sub(" ", text).lower())
    return {stem(w) for w in words if w not in _STOP}


def _share(sentence: str, texts: Sequence[str]) -> float:
    """The share of the sentence's content words that `texts` hold."""
    words = _content(sentence)
    if not words:
        return 1.0
    held = set().union(*(_content(t) for t in texts)) if texts else set()
    return len(words & held) / len(words)


def _digits_backed(term: str, sentence: str, haystack: _Haystack) -> bool:
    """True when a number SelfGraph split off is part of a figure the passages hold.

    SelfGraph reads "3.8.1" as 3, 8 and 1, and "40,000" as 40 and 000. The strict
    check reads the figure whole, against the passages this sentence cites. A number
    that only orders the answer ("Step 2") or names a passage is also let through.
    """
    if not term.isdigit():
        return False
    text = _STRUCTURE.sub(" ", _P_MENTION.sub(" ", _ANY_TAG.sub(" ", sentence)))
    if not re.search(rf"(?<!\d){term}(?!\d)", text):
        return True
    return any(
        term in re.findall(r"\d+", raw) and haystack.holds(kind, value)
        for kind, value, raw in figures(text)
    )


def _worked_number(term: str, sentence: str) -> bool:
    """True for a number SelfGraph split off a plain amount in a made-up example."""
    if not (term.isdigit() and _WORKED.search(sentence)):
        return False
    return any(
        kind == "number" and term in re.findall(r"\d+", raw)
        for kind, _, raw in figures(_ANY_TAG.sub(" ", sentence))
    )


def check_answer(
    answer: str,
    retrieval: Retrieval | Sequence[Passage] | Mapping[int, Passage],
    question: str | None = None,
) -> AnswerCheck:
    """Check an answer against the passages its [Pn] tags point at.

    `retrieval` numbers the passages: a `Retrieval` or a list as P1, P2, ... in order,
    or a mapping from the number to the passage. `question` defaults to the question
    of a `Retrieval`; an untagged sentence that only repeats it is not reported.
    """
    by_number = _numbering(retrieval)
    if question is None and isinstance(retrieval, Retrieval):
        question = retrieval.question
    clean, headings = prepare(answer)
    evidence = [
        {"n": n, "text": f"document {p.document_id}, passage {p.passage_id}\n{p.text}"}
        for n, p in sorted(by_number.items())
    ]
    report = check_citations(numbered(clean), evidence)
    warnings: list[CheckWarning] = []

    tagged = {int(n) for tag in _P_TAG.findall(clean) for n in re.findall(r"\d+", tag)}
    tagged |= {int(n) for n in _P_MENTION.findall(clean)}
    cited = [by_number[n] for n in sorted(tagged) if n in by_number] or list(by_number.values())
    haystack = _Haystack(cited)
    # A sentence about what the passages lack names rules that no cited passage holds,
    # but a retrieved passage usually refers to them. Its figures are read against
    # every retrieved passage.
    everything = _Haystack(list(by_number.values()))
    unsupported_figures = []
    seen: set[tuple[str, str]] = set()
    for sentence in _sentences(clean):
        gap = bool(_GAP.search(sentence))
        if gap:
            warnings.append(CheckWarning(kind="sources", sentence=sentence))
        worked = bool(_WORKED.search(sentence))
        for kind, value, raw in figures(_STRUCTURE.sub(" ", sentence)):
            if (kind, value) in seen or (everything if gap else haystack).holds(kind, value):
                continue
            seen.add((kind, value))
            if worked and kind == "number":
                warnings.append(CheckWarning(kind="example", sentence=sentence, terms=[raw]))
            else:
                unsupported_figures.append(
                    UnsupportedFigure(figure=raw.strip(), kind=kind, sentence=sentence)
                )

    defined = _defined(clean)
    # Words of every retrieved passage and of the question. A name the cited passages
    # lack but another retrieved passage holds is a citation slip, not an invention.
    grounded = _content("\n".join([*(p.text for p in by_number.values()), question or ""]))
    unsupported = []
    for item in report.unsupported:
        sentence = item.sentence
        if _GAP.search(sentence):
            continue
        passages = [by_number[n] for n in item.cited if n in by_number]
        texts = [p.text for p in passages]
        own = _Haystack(passages)
        missing = [
            term
            for term in item.missing
            if not (
                _excused(term, sentence)
                or term in defined
                or _acronym_held(term, [*texts, clean])
                or _digits_backed(term, sentence, own)
            )
        ]
        if not missing:
            continue
        worked = [term for term in missing if _worked_number(term, sentence)]
        missing = [term for term in missing if term not in worked]
        if worked:
            warnings.append(CheckWarning(kind="example", sentence=_tagged(sentence), terms=worked))
        if not missing:
            continue
        if _share(sentence, texts) >= _BACKED and all(
            stem(term.lower()) in grounded for term in missing
        ):
            warnings.append(CheckWarning(kind="name", sentence=_tagged(sentence), terms=missing))
            continue
        unsupported.append(
            UnsupportedSentence(
                sentence=_tagged(sentence), cited=[f"P{n}" for n in item.cited], missing=missing
            )
        )

    uncited = []
    for raw in report.uncited:
        sentence = _tagged(raw)
        if _key(_ANY_TAG.sub(" ", sentence)) in headings or _GAP.search(sentence):
            continue
        if len(re.findall(r"[^\W_]+", sentence)) < 3:
            continue
        if _P_MENTION.search(sentence) or _ABOUT_SOURCES.search(sentence):
            warnings.append(CheckWarning(kind="sources", sentence=sentence))
            continue
        if question and _share(sentence, [question]) >= _REPEATS:
            continue
        uncited.append(sentence)
        warnings.append(CheckWarning(kind="uncited", sentence=sentence))

    unknown = [f"P{n}" for n in report.unknown]
    # An answer that cites nothing at all cannot be traced, so it does not pass.
    cites_something = bool(_ANY_TAG.search(clean))
    failed = not cites_something or bool(unsupported or unknown or unsupported_figures)
    review = any(w.kind != "sources" for w in warnings)
    return AnswerCheck(
        ok=not failed,
        selfgraph_ok=report.ok,
        unsupported_sentences=unsupported,
        unknown_citations=unknown,
        uncited_sentences=uncited,
        unsupported_figures=unsupported_figures,
        level="fail" if failed else ("review" if review else "pass"),
        warnings=warnings,
    )
