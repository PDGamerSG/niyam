"""Pinned benchmark files.

ObliQA-XRef (RegNLP) is a cross-reference-aware regulatory QA benchmark with an
official train / dev / test split. Each file is pinned to a commit and checked
against a SHA-256, so a rerun reads the same bytes.

ObliQA and ObliQA-MP (RegNLP) ask general obligation questions over the same
ADGM documents. They are used for retrieval only: their gold passages are mapped
onto the ObliQA-XRef corpus by `niyam.data.loaders.load_general_items`. Only the
dev (validation) and test files are pinned; the large train files are not needed.

The underlying ADGM regulations are not redistributed in this repository. They
are downloaded from the benchmark authors' own hosting.
"""

from __future__ import annotations

from dataclasses import dataclass

HF_REVISION = "3a7637da6cd4f18f20060180755d6520ba267ae8"
GH_REVISION = "b470e47182d66bc5625199b32d3c60ea5297abfb"

_HF = f"https://huggingface.co/datasets/RegNLP/ObliQA-XRef/resolve/{HF_REVISION}"
OBLIQA_REVISION = "53d87b5b72f9450c56e90cbde216885c8021dbf7"
OBLIQA_MP_REVISION = "bd9d838a72db1ed7ff3ed94d0f20fe98c4d3839d"

_OBLIQA = f"https://huggingface.co/datasets/RegNLP/ObliQA/resolve/{OBLIQA_REVISION}/ObliQA"
_OBLIQA_MP = (
    f"https://huggingface.co/datasets/RegNLP/ObliQA-MP/resolve/{OBLIQA_MP_REVISION}/ObliQA-MP"
)
_GH = f"https://raw.githubusercontent.com/RegNLP/ObliQA-XRef/{GH_REVISION}"


@dataclass(frozen=True)
class SourceFile:
    name: str
    url: str
    sha256: str


SOURCES: dict[str, list[SourceFile]] = {
    "adgm": [
        SourceFile(
            "passage_corpus.jsonl",
            f"{_GH}/data/adgm/processed/passage_corpus.jsonl",
            "bdbb522abf9cef58c29c7609f506c33947c6fed893527e568531c045199a04ad",
        ),
        SourceFile(
            "test.jsonl",
            f"{_HF}/data/adgm/test.jsonl",
            "afa250c714f6fb417a31eb6f77bac7fce0497da935d279f2431ee22fc8786e63",
        ),
        SourceFile(
            "dev.jsonl",
            f"{_HF}/data/adgm/dev.jsonl",
            "59de07f44f6f6141b46c217b175e7d6d69cf43194ba8a717bc02ac2445a0de54",
        ),
        SourceFile(
            "train.jsonl",
            f"{_HF}/data/adgm/train.jsonl",
            "fd83635b3ba8a062b0670a7f90c32b7ba85a1937eb93c1ef84e3f9e0b9af0abd",
        ),
        SourceFile(
            "qrels.txt",
            f"{_HF}/data/adgm/qrels.txt",
            "6473538908e73cbb086e2f83cd075e29aec04833ed4ce2f4363d63bfee734fa9",
        ),
    ],
    "obliqa": [
        SourceFile(
            "ObliQA_dev.json",
            f"{_OBLIQA}/ObliQA_dev.json",
            "cf6584f892c2ddde2da380fadfadea2008be7667f50085c27135b2dd29c14e20",
        ),
        SourceFile(
            "ObliQA_test.json",
            f"{_OBLIQA}/ObliQA_test.json",
            "cdca623b02f248ca736c2c2d98e9b6bebe4a82708f7984ef8f80f9fcd797e1b1",
        ),
    ],
    "obliqa-mp": [
        SourceFile(
            "ObliQA_MultiPassage_val.json",
            f"{_OBLIQA_MP}/ObliQA_MultiPassage_val.json",
            "95e2f2ff0de0839162ed26ac92568e79a472347e2a1e24c1d405ff2252067792",
        ),
        SourceFile(
            "ObliQA_MultiPassage_test.json",
            f"{_OBLIQA_MP}/ObliQA_MultiPassage_test.json",
            "ce04fcbb2db4bdf72305819d571aababa379b3522bb9a046c53c7d9168ec262f",
        ),
    ],
}
