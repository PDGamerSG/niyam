from __future__ import annotations

from conftest import PASSAGES

from niyam.trust import coverage as cov
from niyam.types import Passage

CORPUS = {row["pid"]: Passage(**row) for row in PASSAGES}


def test_words_absent_from_every_passage_are_listed_as_written():
    result = cov.coverage("Does GST apply to a Payment Service Provider in Mumbai?", CORPUS)
    assert result["missing_terms"] == ["GST", "apply", "Mumbai"]
    assert result["note"] == (
        "Not found anywhere in the ADGM corpus: GST, apply, Mumbai. "
        "The answer cannot rely on the corpus for these."
    )


def test_nothing_missing_gives_an_empty_note():
    result = cov.coverage("Must the Payment Service Provider refund the amount?", CORPUS)
    assert result == {"missing_terms": [], "note": ""}


def test_stopwords_rule_numbers_and_repeats():
    words = cov.vocabulary(CORPUS)
    # Rule numbers stay whole; 19.17.2 is in the corpus, 19.99 is not.
    assert cov.missing_terms("Is Rule 19.17.2 or Rule 19.99 within the time?", words) == ["19.99"]
    # Stopwords never count, even when no passage holds them.
    assert "whether" not in words
    assert cov.missing_terms("whether", words) == []
    assert cov.missing_terms("gst GST Gst", words) == ["gst"]
    assert cov.missing_terms("", words) == []


def test_vocabulary_is_built_once_per_passages_object(monkeypatch):
    calls = []
    real = cov.build_vocabulary

    def counting(texts):
        calls.append(1)
        return real(texts)

    monkeypatch.setattr(cov, "build_vocabulary", counting)
    monkeypatch.setattr(cov, "_cache", None)
    first = cov.vocabulary(CORPUS)
    assert cov.vocabulary(CORPUS) is first and len(calls) == 1
    other = dict(CORPUS)
    cov.vocabulary(other)
    assert len(calls) == 2
    assert cov.vocabulary(list(CORPUS.values())) == first
