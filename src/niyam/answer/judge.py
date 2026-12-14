"""The judge: grades an answer against the benchmark's reference answer.

The judge sees the question, the reference answer and the candidate answer text.
It never sees which pipeline produced the answer, nor the retrieved passages.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from niyam.answer.generate import CompletionClient
from niyam.types import Answer, Grade, Usage

JUDGE_MAX_TOKENS = 400
JUDGE_EFFORT = "medium"

SCORES = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}

# The whole judge prompt lives in this one constant: the line before "----" is the
# system prompt, the rest is the user message with three slots.
JUDGE_PROMPT = """\
You grade answers to regulatory compliance questions. You reply with one JSON object only.
----
Compare the candidate answer with the reference answer to the question below.

Labels:
- "correct": the candidate covers the essential requirements of the reference \
answer, including the part that comes from the rule the reference relies on \
through a cross-reference, and does not contradict the reference on any point.
- "partial": the candidate goes in the right direction but misses at least one \
essential element of the reference (for example a condition, an exception, a \
deadline, or the requirement that comes from the cited rule), and does not \
contradict it.
- "incorrect": the candidate is wrong, contradicts the reference on an essential \
point, does not answer the question, or says the information is not available.

Grade only against the reference answer. Wording, order and length do not matter. \
Extra statements that go beyond the reference are not penalised unless they \
contradict it. Do not use outside knowledge to reward or penalise.

Question:
<<QUESTION>>

Reference answer:
<<REFERENCE>>

Candidate answer:
<<CANDIDATE>>

Reply with only this JSON object:
{"rationale": "<one or two sentences naming what is covered, missing or contradicted>", \
"label": "correct" | "partial" | "incorrect"}"""

JUDGE_SYSTEM_PROMPT, JUDGE_USER_TEMPLATE = (part.strip() for part in JUDGE_PROMPT.split("----", 1))
JUDGE_PROMPT_HASH = hashlib.sha256(JUDGE_PROMPT.encode("utf-8")).hexdigest()[:12]

RETRY_SUFFIX = (
    "\n\nYour previous reply could not be read as JSON. Reply with only the JSON "
    'object, for example {"rationale": "...", "label": "partial"}.'
)

# The benchmark marks where the reference answer uses each gold passage, for
# example "[#SRC:05a7c46a-...]". Those markers mean nothing to the judge.
_GOLD_MARKER = re.compile(r"\s*\[#(?:SRC|TGT):[^\]]*\]")
_P_MARKER = re.compile(r"\s*\[\s*P\s*\d{1,3}(?:\s*[,;]\s*P?\s*\d{1,3})*\s*\]", re.I)
_LABEL_RE = re.compile(r'"?label"?\s*[:=]\s*"?\s*(correct|partial|incorrect)\b', re.I)
_RATIONALE_RE = re.compile(r'"rationale"\s*:\s*"((?:[^"\\]|\\.)*)"', re.S)


def judge_prompt_hash() -> str:
    return JUDGE_PROMPT_HASH


def clean_reference(text: str) -> str:
    return _GOLD_MARKER.sub("", text or "").strip()


def clean_candidate(text: str) -> str:
    return _P_MARKER.sub("", text or "").strip()


def build_judge_prompt(question: str, expected_answer: str, answer_text: str) -> tuple[str, str]:
    user = (
        JUDGE_USER_TEMPLATE.replace("<<QUESTION>>", question.strip())
        .replace("<<REFERENCE>>", clean_reference(expected_answer))
        .replace("<<CANDIDATE>>", clean_candidate(answer_text) or "(empty answer)")
    )
    return JUDGE_SYSTEM_PROMPT, user


def parse_grade(raw: str) -> tuple[str, str] | None:
    """(label, rationale) from the judge output, or None when it cannot be read."""
    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
    decoder = json.JSONDecoder()
    for start in [m.start() for m in re.finditer(r"\{", raw)]:
        try:
            obj, _ = decoder.raw_decode(raw, start)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            label = str(obj.get("label", "")).strip().lower()
            if label in SCORES:
                return label, str(obj.get("rationale", "")).strip()
    match = _LABEL_RE.search(raw)
    if match:
        rationale = _RATIONALE_RE.search(raw)
        return match.group(1).lower(), rationale.group(1).strip() if rationale else ""
    return None


@dataclass
class GradeResult:
    grade: Grade
    label: str
    raw_texts: list[str]
    cached: bool
    attempts: int


class ClaudeJudge:
    """Implements the `Judge` protocol."""

    def __init__(
        self,
        client: CompletionClient,
        model: str,
        max_tokens: int = JUDGE_MAX_TOKENS,
        effort: str | None = JUDGE_EFFORT,
    ):
        self.client = client
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort
        self.prompt_hash = JUDGE_PROMPT_HASH

    def grade(self, question: str, expected_answer: str, answer: Answer) -> Grade:
        return self.grade_with_meta(question, expected_answer, answer).grade

    def grade_with_meta(self, question: str, expected_answer: str, answer: Answer) -> GradeResult:
        if answer.abstained or not answer.text.strip():
            # The rubric marks an abstention incorrect; no call is needed for that.
            grade = Grade(correct=False, score=0.0, rationale="The answer abstained.")
            return GradeResult(grade, "incorrect", [], cached=False, attempts=0)

        system, user = build_judge_prompt(question, expected_answer, answer.text)
        usage = Usage()
        raw_texts: list[str] = []
        cached = True
        for attempt in (1, 2):
            prompt = user if attempt == 1 else user + RETRY_SUFFIX
            completion = self.client.complete(
                system, prompt, model=self.model, max_tokens=self.max_tokens, effort=self.effort
            )
            text, call_usage = completion
            usage = usage + call_usage
            raw_texts.append(text)
            cached = cached and bool(getattr(completion, "cached", False))
            parsed = parse_grade(text)
            if parsed is not None:
                label, rationale = parsed
                grade = Grade(
                    correct=label == "correct",
                    score=SCORES[label],
                    rationale=rationale,
                    usage=usage,
                )
                return GradeResult(grade, label, raw_texts, cached=cached, attempts=attempt)

        snippet = raw_texts[-1].strip().replace("\n", " ")[:200]
        grade = Grade(
            correct=False,
            score=0.0,
            rationale=f"Judge output could not be parsed: {snippet}",
            usage=usage,
        )
        return GradeResult(grade, "unparsed", raw_texts, cached=cached, attempts=2)
