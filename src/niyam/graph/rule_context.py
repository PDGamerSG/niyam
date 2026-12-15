"""Context for a rule: its parent passage and where the terms it uses are defined.

Work in progress: the response models come first so the web app can build against them.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SourceKind = Literal["graph", "glossary"]


class Parent(BaseModel):
    """The passage or document a rule belongs to, from its `PART_OF` link."""

    pid: str | None
    label: str
    excerpt: str


class Definition(BaseModel):
    """Where one term used by the rule is defined, with the exact source slice."""

    term: str
    source_kind: SourceKind
    defining_pid: str
    book: str
    quote: str
    start: int
    end: int
    scope_warning: str | None = None


class RuleContext(BaseModel):
    pid: str
    parent: Parent | None = None
    definitions: list[Definition] = Field(default_factory=list)


class RuleContextResponse(BaseModel):
    rules: list[RuleContext]
    partial: bool = False
    warnings: list[str] = Field(default_factory=list)
