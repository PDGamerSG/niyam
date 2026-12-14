"""Shared data contracts.

Every pipeline (vector RAG, BM25, hybrid, graph) returns the same `Retrieval`,
so the answer step, the judge and the metrics treat them identically.
"""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class Passage(BaseModel):
    """One passage of a regulatory document. `pid` is the benchmark's passage id."""

    model_config = ConfigDict(frozen=True)

    pid: str
    document_id: int
    passage_id: str  # position inside the document, for example "19.17.2"
    text: str


class BenchmarkItem(BaseModel):
    """One ObliQA-XRef question with its gold evidence pair."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    question: str
    expected_answer: str
    source_pid: str
    target_pid: str
    method: str  # DPEL or SCHEMA
    difficulty_tier: str = ""
    sampling_regime: str = ""
    persona: str = ""
    split: str = ""
    corpus: str = ""

    @property
    def gold_pids(self) -> tuple[str, str]:
        return (self.source_pid, self.target_pid)


class RetrievalItem(BaseModel):
    """A question scored on retrieval only, with any number of gold passages.

    Used for ObliQA and ObliQA-MP, which have no reference answers, and for
    ObliQA-XRef when it is reported next to them.
    """

    model_config = ConfigDict(frozen=True)

    item_id: str
    question: str
    gold_pids: tuple[str, ...]
    dataset: str = ""
    split: str = ""


Relation = Literal["REFERS_TO", "PART_OF", "DEFINES", "USES_TERM", "SUPERSEDES"]


class PathStep(BaseModel):
    """One edge the retriever walked. `evidence` is the text that created the edge."""

    from_pid: str
    relation: str
    to_pid: str
    evidence: str = ""


class RetrievedPassage(BaseModel):
    passage: Passage
    score: float
    rank: int
    # "seed": found by search. Anything else: reached by walking the graph.
    origin: str = "seed"
    path: list[PathStep] = Field(default_factory=list)


class Retrieval(BaseModel):
    question: str
    retriever: str
    passages: list[RetrievedPassage]
    latency_ms: float = 0.0
    meta: dict = Field(default_factory=dict)

    @property
    def pids(self) -> list[str]:
        return [p.passage.pid for p in self.passages]


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    calls: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cost_usd=self.cost_usd + other.cost_usd,
            latency_ms=self.latency_ms + other.latency_ms,
            calls=self.calls + other.calls,
        )


class Answer(BaseModel):
    text: str
    cited_pids: list[str] = Field(default_factory=list)
    paths: list[PathStep] = Field(default_factory=list)
    model: str = ""
    usage: Usage = Field(default_factory=Usage)
    abstained: bool = False


class Grade(BaseModel):
    correct: bool
    score: float  # 0.0 to 1.0
    rationale: str = ""
    usage: Usage = Field(default_factory=Usage)


@runtime_checkable
class Retriever(Protocol):
    name: str

    def retrieve(self, question: str, k: int = 10) -> Retrieval: ...


@runtime_checkable
class Answerer(Protocol):
    def answer(self, question: str, retrieval: Retrieval) -> Answer: ...


@runtime_checkable
class Judge(Protocol):
    def grade(self, question: str, expected_answer: str, answer: Answer) -> Grade: ...
