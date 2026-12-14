from __future__ import annotations

from selfgraph import check_citations
from trust_fixtures import CORPUS

from niyam.trust.citation_check import check_answer, figures, numbered
from niyam.types import Passage, Retrieval, RetrievedPassage

FEE = Passage(pid="fee", document_id=9, passage_id="4.2.1", text="The annual fee is 25.1%.")


def test_numbered_form():
    assert numbered("Yes [P1][P4]. See [P1, P3].") == "Yes [1][4]. See [1, 3]."


def test_figures_are_kept_whole():
    found = figures(
        "Under Rule 19.17.1(a) the user has thirty (30) days, a 13-month window, "
        "a 1.25% fee, USD 1,000 and Section 3.2 [P1]."
    )
    assert found == [
        ("rule", "19.17.1(a)", "Rule 19.17.1(a)"),
        ("period", "30 day", "thirty (30) days"),
        ("period", "13 month", "13-month"),
        ("percentage", "1.25%", "1.25%"),
        ("number", "1000", "1,000"),
        ("rule", "3.2", "Section 3.2"),
    ]


def test_wrong_decimal_is_caught_where_selfgraph_passes():
    answer = "The annual fee is 1.25% [P1]."
    assert check_citations(numbered(answer), [{"n": 1, "text": FEE.text}]).ok  # the known gap
    result = check_answer(answer, [FEE])
    assert not result.ok
    (figure,) = result.unsupported_figures
    assert (figure.figure, figure.kind) == ("1.25%", "percentage")
    assert check_answer("The annual fee is 25.1 per cent [P1].", [FEE]).ok


def test_supported_answer_against_a_retrieval():
    retrieval = Retrieval(
        question="q",
        retriever="graph",
        passages=[
            RetrievedPassage(passage=p, score=1.0, rank=i) for i, p in enumerate(CORPUS, start=1)
        ],
    )
    answer = (
        "A Payment Service User must notify the provider within thirteen months [P3]. "
        "Under Rule 19.17.2 the user is entitled to redress [P2]."
    )
    result = check_answer(answer, retrieval)
    assert result.ok, result
    wrong = check_answer(answer.replace("thirteen", "18"), retrieval)
    assert [f.figure for f in wrong.unsupported_figures] == ["18 months"]


def test_citations_that_point_at_nothing_and_unsupported_names():
    result = check_answer("The Payment Service User must notify Acme [P1]. See [P5].", CORPUS[2:3])
    assert result.unknown_citations == ["P5"]
    assert result.unsupported_sentences[0].missing == ["Acme"]
    assert result.unsupported_sentences[0].cited == ["P1"]
    assert result.unsupported_sentences[0].sentence.endswith("[P1].")
    assert not result.ok


def test_rule_numbers_match_the_cited_passage_id_and_uncited_lines_are_only_reported():
    result = check_answer("Summary.\nRule 19.17.1 sets 13 months [P1].", CORPUS[2:3])
    assert result.ok
    assert result.uncited_sentences == ["Summary."]
    assert not check_answer("Rule 19.18.1 sets 13 months [P1].", CORPUS[2:3]).ok


def test_an_answer_that_cites_nothing_does_not_pass():
    result = check_answer("The firm must refund the amount within 13 months.", CORPUS)
    assert result.ok is False
    assert result.uncited_sentences
