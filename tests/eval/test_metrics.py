from math import log2

import pytest

from niyam.data import load_items
from niyam.eval.metrics import bootstrap_ci, mcnemar, retrieval_metrics


@pytest.mark.parametrize(
    ("pids", "outcome", "recall"),
    [
        ([], "Neither", 0),
        (["p-tgt"], "TGT-only", 0.5),
        (["p-src", "p-src"], "SRC-only", 0.5),
        (["p-tgt", "p-src"], "Both", 1),
    ],
)
def test_pair_outcomes(corpus_dir, pids, outcome, recall):
    row = retrieval_metrics(load_items(corpus_dir)[0], pids)
    assert row["Recall@10"] == recall
    assert row[outcome + "@10"] == 1
    assert sum(row[k + "@10"] for k in ["Both", "SRC-only", "TGT-only", "Neither"]) == 1
    assert row["PairMRR"] == (0.5 if recall == 1 else 0)


def test_later_rank_and_cutoffs(corpus_dir):
    item = load_items(corpus_dir)[0]
    row = retrieval_metrics(item, ["a", "p-src", "b", "p-tgt"], k=3)
    assert row["Both@3"] == 0
    assert row["PairMRR"] == 0.25
    assert row["MAP@10"] == 0.5
    assert row["nDCG@10"] == pytest.approx((1 / log2(3) + 1 / log2(5)) / (1 + 1 / log2(3)))
    late = retrieval_metrics(item, ["p-src", *map(str, range(9)), "p-tgt"])
    assert late["PairMRR"] == 1 / 11
    assert late["MAP@10"] == 0.5
    assert late["Both@10"] == 0


def test_bootstrap_and_exact_mcnemar():
    assert bootstrap_ci([2.0] * 5) == (2, 2)
    sample = [1, 0] * 50
    low, high = bootstrap_ci(sample)
    assert (low, high) == bootstrap_ci(sample)
    assert low < 0.5 < high
    assert mcnemar(sample, sample)["p"] == 1
    test = mcnemar([0] * 6, [1] * 6)
    assert test["p"] == 2 / 64
    assert test["wins"] == 6 and test["losses"] == 0
    assert test["delta"] == 1
    assert test["ci95"] == (1, 1)
    with pytest.raises(ValueError):
        mcnemar([0], [0, 1])
