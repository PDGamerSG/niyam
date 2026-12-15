"""Context for a rule: its parent passage and where the terms it uses are defined.

Read only. Two batched graph reads per request:

1. `PART_OF`, `USES_TERM` and `DEFINES` links that start at the given passages.
2. `DEFINES` links that end at the terms found in step 1, with the term names.

Entity ids have different prefixes: passages are `passage:<pid>`, terms are
`term:<slug>` and documents are `document:<id>`. `HydraBackend.out_edges` and
`in_edges` add `passage:` to every key, so this module builds its own keys.

None of these links carries quote evidence, so every quote here is cut from the
original passage text, and `text[start:end] == quote` always holds. A definition is
shown with a scope warning: a definition in one book or paragraph is not a meaning
for the whole rulebook.

After the graph results, a bounded exact lookup in the Glossary (GLO) table adds
terms the graph does not know. Those carry `source_kind="glossary"`.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, Field
from selfgraph.stores.hydradb import _sk

from niyam.graph.aliases import ALIASES
from niyam.graph.schema import NAMESPACE
from niyam.i18n.terms import _LIST_MARKER, TABLE_HEADER, _split_aliases
from niyam.types import Passage

SourceKind = Literal["graph", "glossary"]

MAX_PIDS = 10
MAX_TERMS_PER_RULE = 12
MAX_DEFINERS_PER_TERM = 3
MAX_GLOSSARY_PER_RULE = 6
QUOTE_CHARS = 800
EXCERPT_CHARS = 300

CONTEXT_RELATIONS = ("PART_OF", "USES_TERM", "DEFINES")


class Parent(BaseModel):
    """The passage or document a rule belongs to, from its `PART_OF` link.

    `pid` is None when the parent is the whole document. `excerpt` is the start of the
    parent passage text, unchanged; for a heading it is the whole heading.
    """

    pid: str | None
    label: str
    excerpt: str
    document_id: int | None = None


class Definition(BaseModel):
    """Where one term used by the rule is defined, with the exact source slice.

    `start` and `end` are offsets into the text of `defining_pid`.
    """

    term: str
    source_kind: SourceKind
    defining_pid: str
    book: str
    quote: str
    start: int
    end: int
    scope_warning: str | None = None
    defining_label: str = ""
    defined_here: bool = False


class RuleContext(BaseModel):
    pid: str
    label: str = ""
    parent: Parent | None = None
    definitions: list[Definition] = Field(default_factory=list)


class RuleContextResponse(BaseModel):
    rules: list[RuleContext]
    partial: bool = False
    warnings: list[str] = Field(default_factory=list)


def book(document_id: int) -> str:
    return ALIASES.get(document_id, (f"Document {document_id}",))[0]


def rule_label(passage: Passage) -> str:
    return f"{book(passage.document_id)} {passage.passage_id}"


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    """The start of `text`, cut at a space when it is longer than `limit`."""
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return text[: cut if cut > limit // 2 else limit]


# Graph reads


def _key(entity_id: str) -> int:
    return _sk(NAMESPACE, entity_id)


def read_links(backend, pids: Sequence[str]) -> list[tuple[str, str, str]]:
    """(source pid, relation, target entity id) for the context links of `pids`."""
    rows = backend.query(
        "MATCH (a:Entity)-[r:RELATES]->() WHERE a.id IN $ids AND NOT r.ns <> $ns "
        "AND NOT r.is_current <> true AND NOT (NOT r.etype IN $types) "
        "RETURN r.fa AS src, r.tb AS dst, r.etype AS kind",
        ids=[_key("passage:" + pid) for pid in dict.fromkeys(pids)],
        types=list(CONTEXT_RELATIONS),
        label="parent and term links of the given rules",
    )
    return [
        (row["src"].removeprefix("passage:"), row["kind"], row["dst"])
        for row in rows
        if row["src"].startswith("passage:")
    ]


def read_definers(backend, term_ids: Sequence[str]) -> tuple[dict[str, list[str]], dict]:
    """Passages that define each term, and the term names, keyed by term entity id."""
    if not term_ids:
        return {}, {}
    rows = backend.query(
        "MATCH ()-[r:RELATES]->(a:Entity) WHERE a.id IN $ids AND NOT r.ns <> $ns "
        "AND NOT r.is_current <> true AND NOT (NOT r.etype IN $types) "
        "RETURN r.fa AS src, r.tb AS dst, a.name AS name",
        ids=[_key(term) for term in dict.fromkeys(term_ids)],
        types=["DEFINES"],
        label="passages that define the terms these rules use",
    )
    definers: dict[str, list[str]] = defaultdict(list)
    names = {}
    for row in rows:
        if not row["src"].startswith("passage:"):
            continue
        pid = row["src"].removeprefix("passage:")
        if pid not in definers[row["dst"]]:
            definers[row["dst"]].append(pid)
        if row.get("name"):
            names[row["dst"]] = row["name"]
    for pids in definers.values():
        pids.sort()
    return dict(definers), names


# Quotes and scope


_SCOPE = re.compile(r"^\s*(In|For the purposes of|Under)\b", re.I)
_OTHER_DEFINITION = re.compile(r"[\"“]?[A-Z][A-Za-z]+(?: [A-Za-z]+){0,6}[\"”]? means\b")


def definition_span(text: str, term: str) -> tuple[int, int, str]:
    """The slice of `text` that defines `term`, and any scope words before the term.

    The slice starts at the start of the sentence or line and stops before the next
    line that defines another term, or after QUOTE_CHARS.
    """
    pattern = re.compile(r"[\"“]?" + re.escape(term) + r"[\"”]?\s+(?:means|has the meaning)\b")
    match = pattern.search(text) or re.search(re.escape(term), text)
    if match is None:
        end = len(excerpt(text, QUOTE_CHARS))
        return 0, end, ""
    line_start = text.rfind("\n", 0, match.start()) + 1
    sentence = text.rfind(". ", line_start, match.start())
    start = sentence + 2 if sentence >= 0 else line_start
    end = min(len(text), start + QUOTE_CHARS)
    for later in _OTHER_DEFINITION.finditer(text, match.end()):
        line = text.rfind("\n", 0, later.start())
        if line >= match.end():
            end = min(end, line)
            break
    if end < len(text) and end == start + QUOTE_CHARS:
        cut = text.rfind(" ", start, end)
        end = cut if cut > match.end() else end
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end, _scope_words(text[start : match.start()])


def _scope_words(prefix: str) -> str:
    """'In sub paragraph (2)(c), a "' gives 'In sub paragraph (2)(c)'."""
    if not _SCOPE.match(prefix):
        return ""
    words = prefix.split(",")[0] if "," in prefix else prefix
    words = re.sub(r"\s+(?:a|an|the)?\s*[\"“]?\s*$", "", words.strip(), flags=re.I)
    return words.strip(' ,"“')


def scope_warning(rule: Passage, definer: Passage, scope: str, competing: int) -> str | None:
    if definer.pid == rule.pid:
        return f'Limited by its own words: "{scope}".' if scope else None
    notes = []
    if scope:
        notes.append(f'The definition is limited by its own words: "{scope}".')
    if definer.document_id != rule.document_id:
        notes.append(
            f"Defined in {book(definer.document_id)}, a different book from this rule "
            f"({book(rule.document_id)}). It may not apply here."
        )
    if competing > 1:
        notes.append(f"{competing} passages define this term. Check which one applies.")
    if not notes:
        notes.append(
            f"Defined in {rule_label(definer)}. The meaning may be limited to that part "
            "of the rulebook."
        )
    return " ".join(notes)


# Glossary fallback


class GlossaryRow(BaseModel):
    term: str
    pid: str
    start: int
    end: int


def glossary_rows(passage: Passage) -> list[GlossaryRow]:
    """Rows of the Glossary table in `passage` with the offsets of each full row."""
    text = passage.text
    header = text.find(TABLE_HEADER)
    if header < 0:
        return []
    rows: list[list] = []
    position = header + len(TABLE_HEADER)
    for line in text[position:].split("\n"):
        line_start = position
        position += len(line) + 1
        stripped = line.strip()
        if not stripped or stripped.startswith("/Table"):
            continue
        head, tab, _ = stripped.partition("\t")
        lead = line_start + (len(line) - len(line.lstrip()))
        line_end = line_start + len(line.rstrip())
        if tab and head[:1].isalnum() and head[:1].isupper() and not _LIST_MARKER.match(head):
            rows.append([head.strip(), lead, line_end])
        elif rows:
            rows[-1][2] = line_end
    return [
        GlossaryRow(term=name, pid=passage.pid, start=start, end=end)
        for head, start, end in rows
        for name in _split_aliases(head)
    ]


class Glossary:
    """Exact-name lookup of Glossary rows. Built once per corpus."""

    def __init__(self, passages: Mapping[str, Passage]):
        self.rows: dict[str, GlossaryRow] = {}
        for passage in passages.values():
            for row in glossary_rows(passage):
                self.rows.setdefault(row.term, row)
        names = sorted(self.rows, key=len, reverse=True)
        self.pattern = (
            re.compile(r"(?<![A-Za-z])(?:" + "|".join(map(re.escape, names)) + r")(?![A-Za-z])")
            if names
            else None
        )

    def matches(self, text: str, known: Sequence[str] = ()) -> list[GlossaryRow]:
        """Rows whose exact term appears in `text`, in order, longest name first.

        A match inside a `known` term is skipped: "Captive Insurance" inside
        "Captive Insurance Business" is not a use of the shorter term.
        """
        if self.pattern is None:
            return []
        blocked = [
            (m.start(), m.end())
            for name in known
            for m in re.finditer(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])", text)
        ]
        seen = {}
        for match in self.pattern.finditer(text):
            if any(a < match.end() and match.start() < b for a, b in blocked):
                continue
            if _inside_longer_name(text, match.start(), match.end()):
                continue
            seen.setdefault(match.group(0), self.rows[match.group(0)])
        return list(seen.values())


# Capitalised words that start a sentence or a clause rather than a defined name.
_FUNCTION_WORDS = frozenset(
    "A An And Any Each Every For If In Its No Nor Of On Or Such That The Their This "
    "Under Unless When Where Whether Which While".split()
)
_WORD_BEFORE = re.compile(r"([A-Z][A-Za-z]*) $")
_WORD_AFTER = re.compile(r" ([A-Z][A-Za-z]*)")


def _inside_longer_name(text: str, start: int, end: int) -> bool:
    """True when the match is part of a longer capitalised name, such as
    "Service Provider" inside "Payment Service Provider"."""
    before = _WORD_BEFORE.search(text, max(0, start - 40), start)
    after = _WORD_AFTER.match(text, end)
    return bool(
        (before and before.end() == start and before.group(1) not in _FUNCTION_WORDS)
        or (after and after.group(1) not in _FUNCTION_WORDS)
    )


_glossaries: dict[int, tuple[Mapping[str, Passage], Glossary]] = {}


def glossary_for(passages: Mapping[str, Passage]) -> Glossary:
    cached = _glossaries.get(id(passages))
    if cached is None or cached[0] is not passages:
        cached = (passages, Glossary(passages))
        _glossaries.clear()
        _glossaries[id(passages)] = cached
    return cached[1]


_REDIRECT = re.compile(r"\b(?:has the meaning given|as defined in|meaning given in)\b", re.I)


def glossary_definition(row: GlossaryRow, glossary_passage: Passage) -> Definition:
    end = min(row.end, row.start + QUOTE_CHARS)
    if end < row.end:
        cut = glossary_passage.text.rfind(" ", row.start, end)
        end = cut if cut > row.start + len(row.term) else end
    quote = glossary_passage.text[row.start : end]
    warning = "Glossary row found by exact name. A rule or chapter can give a narrower meaning."
    if _REDIRECT.search(quote):
        warning = "The Glossary points to another rule for this meaning. " + warning
    return Definition(
        term=row.term,
        source_kind="glossary",
        defining_pid=row.pid,
        book=book(glossary_passage.document_id),
        quote=quote,
        start=row.start,
        end=end,
        scope_warning=warning,
        defining_label=rule_label(glossary_passage),
    )


# The service


def _position(text: str, term: str) -> int:
    found = text.find(term)
    return found if found >= 0 else len(text)


def rule_context(
    pids: Sequence[str], passages: Mapping[str, Passage], backend=None, graph_error: str = ""
) -> RuleContextResponse:
    """Parents and definitions for up to MAX_PIDS known passages.

    `backend` must offer `query` (HydraDB). Without it, or when a read fails, the
    response is partial and holds only Glossary matches.
    """
    pids = list(dict.fromkeys(pids))
    if not 1 <= len(pids) <= MAX_PIDS:
        raise ValueError(f"Give 1 to {MAX_PIDS} distinct passage ids")
    warnings: list[str] = []
    partial = False
    links: list[tuple[str, str, str]] = []
    definers: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    graph_ok = False
    if backend is None or not hasattr(backend, "query"):
        warnings.append(
            f"Graph unavailable: {graph_error or 'parent and term links need HydraDB'}. "
            "Showing Glossary matches only."
        )
        partial = True
    else:
        try:
            links = read_links(backend, pids)
            terms = sorted({dst for _, kind, dst in links if kind in ("USES_TERM", "DEFINES")})
            definers, names = read_definers(backend, terms)
            graph_ok = True
        except (RuntimeError, OSError, ValueError) as exc:
            warnings.append(f"Graph unavailable: {exc}. Showing Glossary matches only.")
            partial = True
            links, definers, names = [], {}, {}

    by_rule: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for src, kind, dst in links:
        by_rule[src][kind].append(dst)

    glossary = glossary_for(passages)
    rules = []
    for pid in pids:
        rule = passages[pid]
        context = RuleContext(pid=pid, label=rule_label(rule))
        found = by_rule.get(pid, {})
        parents = sorted(set(found.get("PART_OF", [])))
        if parents:
            context.parent = _parent(parents[0], passages)
        elif graph_ok:
            warnings.append(f"{context.label}: no parent link in the graph.")

        graph_terms = {
            term: kind
            for kind in ("DEFINES", "USES_TERM")
            for term in sorted(set(found.get(kind, [])))
        }
        ordered = sorted(
            graph_terms,
            key=lambda t: (_position(rule.text, names.get(t, t)), names.get(t, t)),
        )
        if len(ordered) > MAX_TERMS_PER_RULE:
            partial = True
            warnings.append(
                f"{context.label}: showing {MAX_TERMS_PER_RULE} of {len(ordered)} terms."
            )
            ordered = ordered[:MAX_TERMS_PER_RULE]
        known: dict[str, str] = {}
        for term_id in ordered:
            name = names.get(term_id)
            sources = [p for p in definers.get(term_id, []) if p in passages]
            if graph_terms[term_id] == "DEFINES" or pid in sources:
                # The rule's own definition comes first.
                sources = [pid] + [p for p in sources if p != pid]
            if name is None or not sources:
                warnings.append(f"{context.label}: no definition found for {term_id}.")
                partial = True
                continue
            known[name.lower()] = name
            if len(sources) > MAX_DEFINERS_PER_TERM:
                partial = True
                warnings.append(
                    f"{context.label}: showing {MAX_DEFINERS_PER_TERM} of {len(sources)} "
                    f"definitions of {name}."
                )
            for source in sources[:MAX_DEFINERS_PER_TERM]:
                definer = passages[source]
                start, end, scope = definition_span(definer.text, name)
                context.definitions.append(
                    Definition(
                        term=name,
                        source_kind="graph",
                        defining_pid=source,
                        book=book(definer.document_id),
                        quote=definer.text[start:end],
                        start=start,
                        end=end,
                        scope_warning=scope_warning(rule, definer, scope, len(sources)),
                        defining_label=rule_label(definer),
                        defined_here=source == pid,
                    )
                )

        extra = [
            row
            for row in glossary.matches(rule.text, list(known.values()))
            if row.term.lower() not in known and row.pid != pid
        ]
        if len(extra) > MAX_GLOSSARY_PER_RULE:
            partial = True
            warnings.append(
                f"{context.label}: showing {MAX_GLOSSARY_PER_RULE} of {len(extra)} "
                "Glossary matches."
            )
        for row in extra[:MAX_GLOSSARY_PER_RULE]:
            context.definitions.append(glossary_definition(row, passages[row.pid]))
        rules.append(context)
    return RuleContextResponse(rules=rules, partial=partial, warnings=warnings)


def _parent(entity_id: str, passages: Mapping[str, Passage]) -> Parent | None:
    if entity_id.startswith("document:"):
        try:
            document_id = int(entity_id.removeprefix("document:"))
        except ValueError:
            return None
        return Parent(
            pid=None,
            label=f"{book(document_id)} (whole document)",
            excerpt="",
            document_id=document_id,
        )
    parent = passages.get(entity_id.removeprefix("passage:"))
    if parent is None:
        return None
    return Parent(
        pid=parent.pid,
        label=rule_label(parent),
        excerpt=excerpt(parent.text),
        document_id=parent.document_id,
    )
