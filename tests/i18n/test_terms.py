"""Defined-term rewrite tests with a fake encoder. No model, no network."""

from __future__ import annotations

import numpy as np

from niyam.i18n.terms import (
    TermRewriter,
    defined_terms,
    glossary_terms,
    quoted_terms,
)
from niyam.types import Passage

GLOSSARY = Passage(
    pid="glo",
    document_id=8,
    passage_id="1.2.1.Guidance.4.",
    text=(
        "GEN 4.2 provides further important guidance.\n\n/Table Start\n"
        "Defined Terms\tDefinitions\n"
        "Client Money\tMeans money held by an Authorised Person for a Client.\n"
        "Accepting Deposits\tIn relation to:\n"
        "(a)\tFUNDS, means taking money on deposit; and\n"
        "(b)\tGEN, has the meaning given in FSMR.\n"
        "Abu Dhabi Global Market Financial System or ADGM Financial System\tHas the meaning "
        "given in section 258 of FSMR.\n"
        "Zone 1\tMeans any of the following countries:\n"
        "Australia, Austria and Belgium.\n\n/Table End"
    ),
)
RUNNING = Passage(
    pid="run",
    document_id=12,
    passage_id="4.4.2",
    text='In Rule 4.4.1(a), an "eligible depositor" means a Person who is owed a Deposit.',
)


class WordEncoder:
    """Bag of words over a fixed vocabulary, so similarity is word overlap."""

    VOCAB = ("client", "money", "customer", "fund", "deposit", "country", "system", "person")
    SYNONYMS = {"customer": "client", "funds": "money"}

    def _vector(self, text: str) -> np.ndarray:
        words = [self.SYNONYMS.get(w, w) for w in text.lower().replace(":", " ").split()]
        return np.array([sum(w.startswith(v) for w in words) for v in self.VOCAB], float)

    def embed_terms(self, texts: list[str]) -> np.ndarray:
        self.term_calls = getattr(self, "term_calls", 0) + 1
        return np.stack([self._vector(t) for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._vector(text)


def test_glossary_table_is_read_with_continuations_and_aliases():
    terms = {t.term: t.definition for t in glossary_terms(GLOSSARY)}
    assert set(terms) == {
        "Client Money",
        "Accepting Deposits",
        "Abu Dhabi Global Market Financial System",
        "ADGM Financial System",
        "Zone 1",
    }
    assert "(a) FUNDS, means taking money on deposit" in terms["Accepting Deposits"]
    assert terms["Zone 1"].endswith("Australia, Austria and Belgium.")
    assert glossary_terms(RUNNING) == []


def test_quoted_definitions_and_merge():
    assert [t.term for t in quoted_terms(RUNNING)] == ["eligible depositor"]
    names = [t.term for t in defined_terms([RUNNING, GLOSSARY])]
    assert "eligible depositor" in names and "Client Money" in names
    assert len(names) == len({n.lower() for n in names})


def test_rewrite_adds_the_term_whose_definition_matches():
    rewriter = TermRewriter(defined_terms([GLOSSARY]), WordEncoder(), top=1, min_score=0.3)
    question = "Where must a firm keep customer funds?"
    found = rewriter.matches(question)
    assert [t.term for t, _ in found] == ["Client Money"]
    rewritten = rewriter.rewrite(question)
    assert rewritten.startswith(question)
    assert rewritten.endswith("Defined terms: Client Money")


def test_rewrite_skips_terms_already_present_and_low_scores():
    rewriter = TermRewriter(defined_terms([GLOSSARY]), WordEncoder(), top=3, min_score=0.3)
    question = "What is Client Money held by a person?"
    assert "Client Money" not in rewriter.rewrite(question)[len(question) :]
    strict = TermRewriter(defined_terms([GLOSSARY]), WordEncoder(), top=3, min_score=0.99)
    assert strict.rewrite("customer funds") == "customer funds"
    assert TermRewriter([], WordEncoder()).rewrite("anything") == "anything"
    assert TermRewriter(defined_terms([GLOSSARY]), WordEncoder(), top=0).rewrite("x") == "x"


def test_spelling_follows_the_corpus_only_when_it_clearly_prefers_a_form():
    from niyam.i18n.terms import Spelling

    texts = ["An Authorised Person is recognised."] * 5 + ["The behavior and behaviour."]
    corpus = [
        Passage(pid=f"p{i}", document_id=1, passage_id="1", text=t) for i, t in enumerate(texts)
    ]
    spelling = Spelling(corpus)
    assert spelling("An Authorized Person RECOGNIZED it") == "An Authorised Person RECOGNISED it"
    assert spelling("behavior") == "behavior"  # both forms are in the corpus, rarely
    assert spelling("doctor error") == "doctor error"
