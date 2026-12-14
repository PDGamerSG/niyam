"""LLM client, answer step and judge.

Every retrieval pipeline is answered by the same `ClaudeAnswerer` (same model,
same prompt) and graded by the same `ClaudeJudge`.

    from niyam.answer import build_answerer, build_judge

    answerer = build_answerer()          # show_paths=False for the benchmark
    judge = build_judge()
    answer = answerer.answer(question, retrieval)
    grade = judge.grade(question, expected_answer, answer)
"""

from __future__ import annotations

from niyam.answer.generate import AnswerResult, ClaudeAnswerer
from niyam.answer.judge import (
    JUDGE_PROMPT,
    JUDGE_PROMPT_HASH,
    ClaudeJudge,
    GradeResult,
    judge_prompt_hash,
)
from niyam.answer.llm import (
    BACKEND_ENV,
    Completion,
    LLMClient,
    LLMError,
    NoBackendError,
    select_backend,
)
from niyam.answer.pricing import PRICES, cost_usd
from niyam.answer.prompt import ANSWER_PROMPT_HASH, ANSWER_SYSTEM_PROMPT, build_answer_prompt
from niyam.config import Settings, get_settings


def build_answerer(
    settings: Settings | None = None,
    show_paths: bool = False,
    client: LLMClient | None = None,
) -> ClaudeAnswerer:
    """The answerer used for every pipeline. Raises NoBackendError if no LLM is reachable."""
    settings = settings or get_settings()
    client = client or LLMClient(settings)
    return ClaudeAnswerer(client, model=settings.answer_model, show_paths=show_paths)


def build_judge(settings: Settings | None = None, client: LLMClient | None = None) -> ClaudeJudge:
    """The judge used for every pipeline. Raises NoBackendError if no LLM is reachable."""
    settings = settings or get_settings()
    client = client or LLMClient(settings)
    return ClaudeJudge(client, model=settings.judge_model)


__all__ = [
    "ANSWER_PROMPT_HASH",
    "ANSWER_SYSTEM_PROMPT",
    "BACKEND_ENV",
    "JUDGE_PROMPT",
    "JUDGE_PROMPT_HASH",
    "PRICES",
    "AnswerResult",
    "ClaudeAnswerer",
    "ClaudeJudge",
    "Completion",
    "GradeResult",
    "LLMClient",
    "LLMError",
    "NoBackendError",
    "build_answer_prompt",
    "build_answerer",
    "build_judge",
    "cost_usd",
    "judge_prompt_hash",
    "select_backend",
]
