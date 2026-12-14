from __future__ import annotations

import pytest
from answer_fakes import FakeClient

from niyam.answer import JUDGE_PROMPT_HASH, ClaudeJudge, judge_prompt_hash
from niyam.answer.judge import (
    JUDGE_SYSTEM_PROMPT,
    build_judge_prompt,
    clean_reference,
    parse_grade,
)
from niyam.types import Answer

REFERENCE = (
    "The provider must refund [#SRC:05a7c46a-5ae7] unless the user notified late "
    "[#TGT:af65ff3c-f0e5]."
)


@pytest.mark.parametrize(
    ("raw", "label"),
    [
        ('{"rationale": "Covers both parts.", "label": "correct"}', "correct"),
        ('```json\n{"rationale": "Misses the deadline.", "label": "Partial"}\n```', "partial"),
        ('Here is my grade:\n{"label": "incorrect", "rationale": "Wrong."}\nDone.', "incorrect"),
        ('{"rationale": "unterminated, "label": "partial"', "partial"),
        ("label: correct", "correct"),
    ],
)
def test_parse_grade_formats(raw, label):
    parsed = parse_grade(raw)
    assert parsed is not None
    assert parsed[0] == label


def test_parse_grade_rejects_garbage():
    assert parse_grade("I think it is mostly fine.") is None
    assert parse_grade('{"label": "great"}') is None


def test_judge_prompt_contents_hide_pipeline_and_passages():
    system, user = build_judge_prompt(
        "May the user claim late?", REFERENCE, "Yes, refund applies [P1][P2, P3]."
    )
    assert system == JUDGE_SYSTEM_PROMPT
    assert "May the user claim late?" in user
    assert "#SRC" not in user and "#TGT" not in user
    assert "[P1]" not in user and "P3" not in user
    assert "Yes, refund applies." in user
    for label in ("correct", "partial", "incorrect"):
        assert f'"{label}"' in user
    assert clean_reference(REFERENCE).endswith("notified late.")


def test_judge_prompt_hash_is_short_and_stable():
    assert len(JUDGE_PROMPT_HASH) == 12
    assert judge_prompt_hash() == JUDGE_PROMPT_HASH


@pytest.mark.parametrize(
    ("label", "correct", "score"),
    [("correct", True, 1.0), ("partial", False, 0.5), ("incorrect", False, 0.0)],
)
def test_grade_scores(label, correct, score):
    client = FakeClient([f'{{"rationale": "r", "label": "{label}"}}'])
    grade = ClaudeJudge(client, model="claude-sonnet-5-5").grade(
        "q", REFERENCE, Answer(text="Refund applies.")
    )
    assert grade.correct is correct
    assert grade.score == score
    assert grade.rationale == "r"
    assert grade.usage.calls == 1
    assert client.calls[0]["model"] == "claude-sonnet-5-5"


def test_judge_retries_once_on_unparseable_output():
    client = FakeClient(["not json at all", '{"rationale": "ok", "label": "partial"}'])
    result = ClaudeJudge(client, model="m").grade_with_meta("q", REFERENCE, Answer(text="a"))
    assert result.grade.score == 0.5
    assert result.attempts == 2
    assert len(client.calls) == 2
    assert client.calls[1]["user"] != client.calls[0]["user"]  # a new cache key
    assert result.grade.usage.calls == 2
    assert result.grade.usage.input_tokens == 200


def test_judge_gives_up_after_second_unparseable_output():
    client = FakeClient(["nope", "still nope"])
    result = ClaudeJudge(client, model="m").grade_with_meta("q", REFERENCE, Answer(text="a"))
    assert result.label == "unparsed"
    assert result.grade.correct is False
    assert result.grade.score == 0.0
    assert "could not be parsed" in result.grade.rationale
    assert len(client.calls) == 2


def test_abstained_answer_is_incorrect_without_a_call():
    client = FakeClient(['{"label": "correct"}'])
    grade = ClaudeJudge(client, model="m").grade(
        "q", REFERENCE, Answer(text="INSUFFICIENT: no.", abstained=True)
    )
    assert grade.score == 0.0 and not grade.correct
    assert client.calls == []
