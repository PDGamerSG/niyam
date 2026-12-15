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
from typing import Literal

from pydantic import BaseModel, Field

from niyam.trust.models import Obligation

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
