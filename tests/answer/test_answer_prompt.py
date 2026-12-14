from __future__ import annotations

from answer_fakes import FakeClient, passage, sample_retrieval

from niyam.answer import ClaudeAnswerer
from niyam.answer.prompt import (
    ANSWER_PROMPT_HASH,
    ANSWER_SYSTEM_PROMPT,
    MIN_PASSAGE_CHARS,
    PASSAGE_CHAR_LIMIT,
    TOTAL_CHAR_LIMIT,
    build_answer_prompt,
    parse_answer,
)
from niyam.types import Retrieval, RetrievedPassage


def test_prompt_numbers_passages_with_document_and_passage_ids():
    retrieval = sample_retrieval()
    prompt = build_answer_prompt("Can the user claim a refund late?", retrieval)
    assert prompt.system == ANSWER_SYSTEM_PROMPT
    assert "Can the user claim a refund late?" in prompt.user
    assert "[P1] document 3, passage 19.19.1.(1)" in prompt.user
    assert "[P2] document 3, passage 19.17.1" in prompt.user
    assert "[P3] document 7, passage 2.1" in prompt.user
    assert prompt.user.index("[P1]") < prompt.user.index("[P2]") < prompt.user.index("[P3]")
    assert "within 13 months" in prompt.user
    assert [p.passage.pid for p in prompt.numbered] == ["p-src", "p-tgt", "p-other"]
    # The retriever name must not reach the model.
    assert "graph" not in prompt.user


def test_system_prompt_asks_for_complete_grounded_cited_answer():
    for phrase in ("obligation", "condition", "exception", "deadline", "[P2]", "INSUFFICIENT"):
        assert phrase in ANSWER_SYSTEM_PROMPT
    assert len(ANSWER_PROMPT_HASH) == 12


def test_show_paths_adds_label_only_to_walked_passages():
    retrieval = sample_retrieval()
    plain = build_answer_prompt("q", retrieval, show_paths=False)
    labelled = build_answer_prompt("q", retrieval, show_paths=True)
    assert "cited by" not in plain.user
    assert "cited by [P1] via 'Rule 19.17.1'" in labelled.user
    assert labelled.user.count("cited by") == 1
    # The label sits right under the header of the passage it describes.
    lines = labelled.user.splitlines()
    header = lines.index("[P2] document 3, passage 19.17.1")
    assert lines[header + 1] == "cited by [P1] via 'Rule 19.17.1'"
    assert plain.system == labelled.system


def test_show_paths_names_missing_source_and_multi_step_paths():
    from niyam.types import PathStep

    a, c = passage("a", "A"), passage("c", "C")
    steps = [
        PathStep(from_pid="a", relation="REFERS_TO", to_pid="b", evidence="Rule 1"),
        PathStep(from_pid="b", relation="DEFINES", to_pid="c", evidence=""),
    ]
    retrieval = Retrieval(
        question="q",
        retriever="x",
        passages=[
            RetrievedPassage(passage=a, score=1, rank=1),
            RetrievedPassage(passage=c, score=1, rank=2, origin="DEFINES", path=steps),
        ],
    )
    text = build_answer_prompt("q", retrieval, show_paths=True).user
    assert "linked from a passage not shown by DEFINES (path: [P1] -> a passage not shown" in text


def test_long_passage_is_truncated_and_total_is_bounded():
    huge = passage("huge", "x" * 152_049)
    many = [passage(f"p{i}", "y" * 20_000) for i in range(12)]
    retrieval = Retrieval(
        question="q",
        retriever="r",
        passages=[
            RetrievedPassage(passage=p, score=1.0, rank=i + 1) for i, p in enumerate([huge, *many])
        ],
    )
    prompt = build_answer_prompt("q", retrieval)
    assert "x" * PASSAGE_CHAR_LIMIT in prompt.user
    assert "x" * (PASSAGE_CHAR_LIMIT + 1) not in prompt.user
    assert "passage cut here, 144049 characters omitted" in prompt.user
    # Every passage still appears, each with at least the minimum.
    assert "[P13]" in prompt.user
    assert "y" * MIN_PASSAGE_CHARS in prompt.user
    assert len(prompt.user) < TOTAL_CHAR_LIMIT + 13 * (MIN_PASSAGE_CHARS + 200)


def test_duplicate_passages_are_shown_once():
    retrieval = sample_retrieval()
    retrieval.passages.append(retrieval.passages[0])
    prompt = build_answer_prompt("q", retrieval)
    assert "[P4]" not in prompt.user


def test_parse_answer_reads_citations_from_text_and_cited_line():
    raw = (
        "ANSWER: The provider must refund [P1], unless notice came after 13 months "
        "[P2][P3, P5].\nCITED: P1, P2, P4"
    )
    parsed = parse_answer(raw)
    assert parsed.text.startswith("The provider must refund [P1]")
    assert "CITED" not in parsed.text
    assert parsed.cited_numbers == [1, 2, 3, 5, 4]
    assert not parsed.abstained


def test_parse_answer_without_labels_and_with_markdown():
    assert parse_answer("Refund is due [P2].").cited_numbers == [2]
    parsed = parse_answer("**ANSWER:** Refund is due [P1].\n**CITED:** P1")
    assert parsed.text == "Refund is due [P1]."
    assert parsed.cited_numbers == [1]


def test_parse_answer_abstention():
    parsed = parse_answer("ANSWER: INSUFFICIENT: no time limit is stated.\nCITED: NONE")
    assert parsed.abstained
    assert parsed.cited_numbers == []
    assert parse_answer("").abstained


def test_answerer_maps_citations_to_pids_and_fills_paths():
    retrieval = sample_retrieval()
    client = FakeClient(["ANSWER: Refund is due [P1] within 13 months [P2] [P9].\nCITED: P1, P2"])
    answerer = ClaudeAnswerer(client, model="claude-haiku-5-5")
    answer = answerer.answer(retrieval.question, retrieval)
    assert answer.cited_pids == ["p-src", "p-tgt"]  # P9 does not exist and is dropped
    assert [(s.from_pid, s.to_pid) for s in answer.paths] == [("p-src", "p-tgt")]
    assert answer.model == "claude-haiku-5-5"
    assert answer.usage.input_tokens == 100
    assert not answer.abstained
    assert client.calls[0]["model"] == "claude-haiku-5-5"
    assert "cited by" not in client.calls[0]["user"]


def test_answerer_with_show_paths_uses_labels_and_still_fills_paths():
    retrieval = sample_retrieval()
    client = FakeClient(["ANSWER: Late claims are limited [P2].\nCITED: P2"])
    answer = ClaudeAnswerer(client, model="m", show_paths=True).answer("q", retrieval)
    assert "cited by [P1] via 'Rule 19.17.1'" in client.calls[0]["user"]
    assert answer.cited_pids == ["p-tgt"]
    assert len(answer.paths) == 1


def test_answerer_abstains():
    retrieval = sample_retrieval()
    client = FakeClient(["ANSWER: INSUFFICIENT: nothing about fees.\nCITED: NONE"])
    result = ClaudeAnswerer(client, model="m").answer_with_meta("fees?", retrieval)
    assert result.answer.abstained
    assert result.answer.cited_pids == []
    assert result.answer.paths == []
    assert result.backend == "fake"
    assert result.cached is False
