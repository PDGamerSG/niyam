from __future__ import annotations

from niyam.data.loaders import load_corpus
from niyam.retrieve.bm25 import BM25Retriever, tokenize
from niyam.types import Retriever


def test_tokenize_keeps_rule_numbers():
    assert tokenize("Subject to Rule 19.17.2, the Firm must") == [
        "subject", "to", "rule", "19.17.2", "the", "firm", "must",
    ]


def test_bm25_ranks_matching_passage_first(corpus_dir):
    retriever = BM25Retriever(load_corpus(corpus_dir))
    assert isinstance(retriever, Retriever)
    result = retriever.retrieve("adequate capital resources", k=2)
    assert result.pids[0] == "p-other"
    assert result.passages[0].rank == 1
    assert result.passages[0].origin == "seed"


def test_bm25_empty_question(corpus_dir):
    retriever = BM25Retriever(load_corpus(corpus_dir))
    assert retriever.retrieve("???", k=3).passages == []
