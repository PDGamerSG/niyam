from __future__ import annotations

from selfgraph import check_citations
from trust_fixtures import CORPUS

from niyam.trust.citation_check import check_answer, figures, numbered, prepare
from niyam.types import Passage, Retrieval, RetrievedPassage

FEE = Passage(pid="fee", document_id=9, passage_id="4.2.1", text="The annual fee is 25.1%.")
SRC, TGT, TIME, OTHER = CORPUS
RIE = Passage(
    pid="rie",
    document_id=10,
    passage_id="3.8.1",
    text=(
        "A Recognised Investment Exchange must notify the Regulator in writing within five "
        "Business Days of any change to its settlement arrangements under Rule 3.8.2(a)."
    ),
)
TABLE = Passage(
    pid="table",
    document_id=13,
    passage_id="A4.3.13",
    text="Other collateral or exposure type\tStandard Supervisory Haircut (%)\nGold\t15",
)


def _retrieval(*passages: Passage, question: str = "q") -> Retrieval:
    return Retrieval(
        question=question,
        retriever="graph",
        passages=[RetrievedPassage(passage=p, score=1.0, rank=i) for i, p in enumerate(passages)],
    )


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
    result = check_answer("The user is late.\nRule 19.17.1 sets 13 months [P1].", CORPUS[2:3])
    assert result.ok
    assert result.level == "review"
    assert result.uncited_sentences == ["The user is late."]
    assert [(w.kind, w.sentence) for w in result.warnings] == [("uncited", "The user is late.")]
    assert not check_answer("Rule 19.18.1 sets 13 months [P1].", CORPUS[2:3]).ok


def test_an_answer_that_cites_nothing_does_not_pass():
    result = check_answer("The firm must refund the amount within 13 months.", CORPUS)
    assert result.ok is False
    assert result.uncited_sentences


# Answers the judge marked correct were failed by the check for the reasons below. Each
# test keeps one of them passing and shows that a real miss of the same shape still
# fails.


def test_a_word_that_only_opens_a_sentence_or_a_label_is_not_a_name():
    answer = (
        "Because the transaction was not authorised, the Payment Service Provider must refund "
        "the amount [P1].\n"
        "**Timing and scope:** Separately, a Payment Service User must notify the provider "
        "within 13 months [P2]."
    )
    result = check_answer(answer, [SRC, TIME])
    assert result.selfgraph_ok is False  # SelfGraph flags "Because", "Timing", "Separately"
    assert result.ok and result.level == "pass", result
    invented = check_answer(answer.replace("the provider within", "Acme within"), [SRC, TIME])
    assert not invented.ok
    assert invented.unsupported_sentences[0].missing == ["Acme"]


def test_list_numbers_bold_and_markdown_are_not_figures():
    answer = (
        "### Steps\n"
        "1. The Payment Service Provider must refund the amount [P1].\n"
        "**2.** A Payment Service User must notify the provider within 13 months [P2].\n"
        "- **Redress:** the user is entitled to redress [P3]."
    )
    result = check_answer(answer, [SRC, TIME, TGT])
    assert result.ok and result.level == "pass", result
    wrong = check_answer(answer.replace("13 months", "14 months"), [SRC, TIME, TGT])
    assert [f.figure for f in wrong.unsupported_figures] == ["14 months"]


def test_tags_that_point_into_a_passage_are_read_as_plain_tags():
    assert prepare("Refund it [P1(b)][P2a]. See [P3, Rule 19.17.1] and [P1(a)-(c)].")[0] == (
        "Refund it [P1][P2]. See [P3] and [P1]."
    )
    answer = "A Payment Service User must notify the provider within 13 months [P1(a)(ii)]."
    result = check_answer(answer, [TIME])
    assert result.ok and not result.unknown_citations, result
    assert not check_answer(answer.replace("13", "31"), [TIME]).ok
    assert check_answer(
        "The user must notify within 13 months [P4(a)].", [TIME]
    ).unknown_citations == ["P4"]


def test_list_items_take_the_tags_of_the_line_that_introduces_them():
    answer = (
        "Under Rule 3.8.1 a Recognised Investment Exchange must [P1]:\n"
        "- notify the Regulator in writing;\n"
        "- do so within five Business Days of any change to its settlement arrangements."
    )
    result = check_answer(answer, [RIE])
    assert result.ok and result.level == "pass", result
    assert result.uncited_sentences == []
    wrong = check_answer(answer.replace("five Business", "ten Business"), [RIE])
    assert [f.figure for f in wrong.unsupported_figures] == ["ten Business Days"]


def test_headings_gap_sentences_and_a_repeated_question_are_not_claims():
    question = "When must a Payment Service User notify the provider?"
    answer = (
        "## Notification deadline\n"
        "When must a Payment Service User notify the provider?\n"
        "A Payment Service User must notify the provider within 13 months [P1].\n"
        "The passages do not say what happens under Rule 19.17.2 if the user is late."
    )
    result = check_answer(answer, _retrieval(TIME, TGT, question=question))
    assert result.ok and result.uncited_sentences == [], result
    assert [w.kind for w in result.warnings] == ["sources"]
    assert result.level == "pass"
    # A rule number in a gap sentence must still be one a retrieved passage names.
    wrong = check_answer(answer.replace("19.17.2", "19.17.9"), _retrieval(TIME, TGT))
    assert [f.figure for f in wrong.unsupported_figures] == ["Rule 19.17.9"]
    abstain = check_answer("INSUFFICIENT: the passages do not give the fee.", [FEE])
    assert abstain.uncited_sentences == [] and not abstain.ok  # it cites nothing


def test_an_acronym_the_passages_or_the_answer_spell_out_is_held():
    answer = (
        "The RIE must notify the Regulator within five Business Days [P1]. "
        "This covers a volume-weighted average price (VWAP) change [P1]. "
        "A VWAP change counts as a change to its settlement arrangements [P1]."
    )
    result = check_answer(answer, [RIE])
    assert not result.unsupported_sentences, result
    unknown = check_answer("The DFSA must be notified within five Business Days [P1].", [RIE])
    assert unknown.unsupported_sentences[0].missing == ["DFSA"]


def test_rule_parts_and_split_numbers():
    ok = check_answer("Under Rule 3.8.2(a), notify within five Business Days [P1].", [RIE])
    assert ok.ok, ok
    wrong_part = check_answer("Under Rule 3.8.2(b), notify within five Business Days [P1].", [RIE])
    assert [f.figure for f in wrong_part.unsupported_figures] == ["Rule 3.8.2(b)"]


def test_a_period_may_be_less_precise_than_the_passage_but_not_more():
    assert check_answer("Notify within five days [P1].", [RIE]).ok
    calendar = Passage(pid="c", document_id=1, passage_id="1.1", text="Pay within 5 days.")
    assert not check_answer("Pay within 5 Business Days [P1].", [calendar]).ok


def test_a_percentage_from_a_table_with_a_percent_heading():
    assert check_answer("The haircut for gold is 15% [P1].", [TABLE]).ok
    assert not check_answer("The haircut for gold is 16% [P1].", [TABLE]).ok


def test_a_name_from_another_retrieved_passage_is_a_warning_not_a_failure():
    # P2 holds "Authorised Person"; the sentence cites P1, which does not.
    answer = "An Authorised Person must notify the provider within 13 months [P1]."
    result = check_answer(answer, [TIME, OTHER])
    assert result.ok and result.level == "review", result
    (warning,) = result.warnings
    assert warning.kind == "name" and warning.terms == ["Authorised", "Person"]
    # The same name with no retrieved passage that holds it fails.
    assert not check_answer(answer, [TIME]).ok


def test_a_sentence_with_no_supporting_passage_fails():
    answer = "The Payment Service Provider must refund the amount [P1]."
    assert check_answer(answer, [SRC]).ok
    result = check_answer(answer, [OTHER])
    assert not result.ok and result.level == "fail"
    assert result.unsupported_sentences[0].cited == ["P1"]


def test_a_passage_named_in_the_text_counts_for_figures():
    answer = "Rule 19.17.1 sets the limit [P2]. P1 gives 13 months."
    result = check_answer(answer, [TIME, TGT])
    assert not result.unsupported_figures, result
    assert result.uncited_sentences == []


def test_amounts_in_a_made_up_example_are_a_warning():
    answer = (
        "The annual fee is 25.1% [P1]. For example, on a balance of 1,000,000 the fee is "
        "251,000 [P1]."
    )
    result = check_answer(answer, [FEE])
    assert result.ok and result.level == "review", result
    assert {w.kind for w in result.warnings} == {"example"}
    # Outside an example the same amount fails, and so does a wrong rate inside one.
    assert not check_answer("The annual fee is 251,000 [P1].", [FEE]).ok
    assert not check_answer(answer.replace("25.1%", "25.2%"), [FEE]).ok
