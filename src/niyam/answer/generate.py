"""The answer step: the same model and prompt for every pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from niyam.answer.llm import Completion
from niyam.answer.prompt import (
    BuiltPrompt,
    build_answer_prompt,
    parse_answer,
    paths_for,
)
from niyam.types import Answer, Retrieval

ANSWER_MAX_TOKENS = 1500
ANSWER_EFFORT = "medium"


class CompletionClient(Protocol):
    def complete(
        self,
        system: str,
        user: str,
        model: str,
        max_tokens: int = ...,
        effort: str | None = ...,
        use_cache: bool = ...,
    ) -> Completion: ...


@dataclass
class AnswerResult:
    """An answer plus facts the `Answer` type has no field for."""

    answer: Answer
    prompt: BuiltPrompt
    raw_text: str
    cached: bool
    backend: str
    reported_cost_usd: float | None


class ClaudeAnswerer:
    """Answers a question from a `Retrieval`. Implements the `Answerer` protocol."""

    def __init__(
        self,
        client: CompletionClient,
        model: str,
        show_paths: bool = False,
        max_tokens: int = ANSWER_MAX_TOKENS,
        effort: str | None = ANSWER_EFFORT,
    ):
        self.client = client
        self.model = model
        self.show_paths = show_paths
        self.max_tokens = max_tokens
        self.effort = effort

    def answer(self, question: str, retrieval: Retrieval) -> Answer:
        return self.answer_with_meta(question, retrieval).answer

    def answer_with_meta(self, question: str, retrieval: Retrieval) -> AnswerResult:
        prompt = build_answer_prompt(question, retrieval, show_paths=self.show_paths)
        completion = self.client.complete(
            prompt.system,
            prompt.user,
            model=self.model,
            max_tokens=self.max_tokens,
            effort=self.effort,
        )
        raw_text, usage = completion
        parsed = parse_answer(raw_text)
        cited: list[str] = []
        for number in parsed.cited_numbers:
            pid = prompt.pid_for(number)
            if pid is not None and pid not in cited:
                cited.append(pid)
        answer = Answer(
            text=parsed.text,
            cited_pids=cited,
            paths=paths_for(cited, retrieval),
            model=self.model,
            usage=usage,
            abstained=parsed.abstained,
        )
        return AnswerResult(
            answer=answer,
            prompt=prompt,
            raw_text=raw_text,
            cached=bool(getattr(completion, "cached", False)),
            backend=str(getattr(completion, "backend", "")),
            reported_cost_usd=getattr(completion, "reported_cost_usd", None),
        )
