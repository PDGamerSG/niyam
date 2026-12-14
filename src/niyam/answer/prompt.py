"""The answer prompt and the parser for its output.

Every pipeline gets the same system prompt and the same passage format. The only
optional extra is `show_paths`: a passage reached by a graph walk then carries one
label line naming the passage that cites it. The benchmark runs with it off.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from niyam.types import PathStep, Retrieval, RetrievedPassage

# A few passages in the corpus are very long (the longest is 152,049 characters).
# Each passage is cut to PASSAGE_CHAR_LIMIT, and all passages together to
# TOTAL_CHAR_LIMIT. Every passage keeps at least MIN_PASSAGE_CHARS.
PASSAGE_CHAR_LIMIT = 8_000
TOTAL_CHAR_LIMIT = 48_000
MIN_PASSAGE_CHARS = 400

ABSTAIN_MARKER = "INSUFFICIENT"

ANSWER_SYSTEM_PROMPT = f"""\
You are a regulatory compliance analyst. You answer questions about financial \
regulations using only the numbered passages you are given.

Rules:
- Use only the passages. Do not use outside knowledge, and do not invent rule numbers.
- Give a complete compliance answer. State every obligation, condition, exception, \
time limit and deadline from every passage that bears on the question. When a \
passage refers to another rule and that rule is also among the passages, combine \
what both say.
- Cite the passages you rely on by number in square brackets, such as [P2] or \
[P1][P4], right after the statement they support.
- If the passages do not contain what is needed to answer the question, begin the \
answer with "{ABSTAIN_MARKER}:" followed by one sentence saying what is missing.
- Write in plain English.

Reply in exactly this format:
ANSWER: <your answer, with citations>
CITED: <the passage numbers you relied on, such as P1, P3, or NONE>"""

ANSWER_USER_TEMPLATE = """\
Question:
{question}

Passages:

{passages}"""


def answer_prompt_hash() -> str:
    """Short hash of the answer prompt text, for reports."""
    blob = (ANSWER_SYSTEM_PROMPT + "\n----\n" + ANSWER_USER_TEMPLATE).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:12]


ANSWER_PROMPT_HASH = answer_prompt_hash()


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    return text[:limit].rstrip() + f"\n[... passage cut here, {omitted} characters omitted]"


def _ref(pid: str, numbers: dict[str, int]) -> str:
    return f"[P{numbers[pid]}]" if pid in numbers else "a passage not shown"


def path_label(item: RetrievedPassage, numbers: dict[str, int]) -> str | None:
    """One line describing how a graph walk reached this passage, or None for a seed."""
    if item.origin == "seed" or not item.path:
        return None
    last = item.path[-1]
    via = f" via '{last.evidence.strip()}'" if last.evidence.strip() else ""
    if last.relation == "REFERS_TO":
        label = f"cited by {_ref(last.from_pid, numbers)}{via}"
    else:
        label = f"linked from {_ref(last.from_pid, numbers)} by {last.relation}{via}"
    if len(item.path) > 1:
        chain = [_ref(step.from_pid, numbers) for step in item.path] + ["this passage"]
        label += " (path: " + " -> ".join(chain) + ")"
    return label


@dataclass
class BuiltPrompt:
    system: str
    user: str
    # P-number (1-based) to the passage it labels, in prompt order.
    numbered: list[RetrievedPassage] = field(default_factory=list)

    def pid_for(self, number: int) -> str | None:
        if 1 <= number <= len(self.numbered):
            return self.numbered[number - 1].passage.pid
        return None


def build_answer_prompt(
    question: str,
    retrieval: Retrieval,
    show_paths: bool = False,
    passage_char_limit: int = PASSAGE_CHAR_LIMIT,
    total_char_limit: int = TOTAL_CHAR_LIMIT,
) -> BuiltPrompt:
    """Number the retrieved passages [P1]..[Pn] in retrieval order and build the prompt."""
    items: list[RetrievedPassage] = []
    seen: set[str] = set()
    for item in retrieval.passages:
        if item.passage.pid not in seen:
            seen.add(item.passage.pid)
            items.append(item)
    numbers = {item.passage.pid: i for i, item in enumerate(items, start=1)}

    blocks = []
    remaining = total_char_limit
    for i, item in enumerate(items, start=1):
        p = item.passage
        limit = max(MIN_PASSAGE_CHARS, min(passage_char_limit, remaining))
        text = truncate(p.text.strip(), limit)
        remaining -= min(len(p.text.strip()), limit)
        header = f"[P{i}] document {p.document_id}, passage {p.passage_id}"
        lines = [header]
        if show_paths:
            label = path_label(item, numbers)
            if label:
                lines.append(label)
        lines.append(text)
        blocks.append("\n".join(lines))

    passages = "\n\n".join(blocks) if blocks else "(no passages were retrieved)"
    user = ANSWER_USER_TEMPLATE.format(question=question.strip(), passages=passages)
    return BuiltPrompt(system=ANSWER_SYSTEM_PROMPT, user=user, numbered=items)


# --------------------------------------------------------------------------- parsing

_P_REF = re.compile(r"\bP\s*(\d{1,3})\b", re.I)
_BRACKET_REF = re.compile(r"\[\s*P\s*\d{1,3}(?:\s*[,;]\s*P?\s*\d{1,3})*\s*\]", re.I)
_ANSWER_HEAD = re.compile(r"^\s*\**\s*ANSWER\s*\**\s*:\s*\**\s*", re.I)
_CITED_LINE = re.compile(r"^\s*\**\s*CITED\s*\**\s*:(.*)$", re.I | re.M)


@dataclass
class ParsedAnswer:
    text: str
    cited_numbers: list[int]
    abstained: bool


def parse_answer(raw: str) -> ParsedAnswer:
    """Split the model output into answer text, cited P-numbers and abstention.

    Accepts the requested ANSWER:/CITED: format and degrades gracefully when the
    model drops either label.
    """
    raw = (raw or "").strip()
    cited_lines = list(_CITED_LINE.finditer(raw))
    cited_match = cited_lines[-1] if cited_lines else None  # the last CITED line wins
    body = raw[: cited_match.start()] if cited_match else raw
    body = _ANSWER_HEAD.sub("", body, count=1).strip()

    numbers: list[int] = []
    for bracket in _BRACKET_REF.finditer(body):
        numbers += [int(n) for n in re.findall(r"\d{1,3}", bracket.group(0))]
    if cited_match:
        numbers += [int(n) for n in _P_REF.findall(cited_match.group(1))]
    ordered = list(dict.fromkeys(numbers))

    plain = body.lstrip("*_ \n")
    abstained = not body or plain.upper().startswith(ABSTAIN_MARKER)
    return ParsedAnswer(text=body, cited_numbers=ordered, abstained=abstained)


def paths_for(pids: list[str], retrieval: Retrieval) -> list[PathStep]:
    """The walk steps behind the given passages, without duplicates."""
    by_pid = {item.passage.pid: item for item in retrieval.passages}
    steps: list[PathStep] = []
    seen: set[tuple[str, str, str]] = set()
    for pid in pids:
        item = by_pid.get(pid)
        if item is None:
            continue
        for step in item.path:
            key = (step.from_pid, step.relation, step.to_pid)
            if key not in seen:
                seen.add(key)
                steps.append(step)
    return steps
