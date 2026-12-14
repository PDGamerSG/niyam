"""Pinned benchmark files.

ObliQA-XRef (RegNLP) is a cross-reference-aware regulatory QA benchmark with an
official train / dev / test split. Each file is pinned to a commit and checked
against a SHA-256, so a rerun reads the same bytes.

The underlying ADGM regulations are not redistributed in this repository. They
are downloaded from the benchmark authors' own hosting.
"""

from __future__ import annotations

from dataclasses import dataclass

HF_REVISION = "3a7637da6cd4f18f20060180755d6520ba267ae8"
GH_REVISION = "b470e47182d66bc5625199b32d3c60ea5297abfb"

_HF = f"https://huggingface.co/datasets/RegNLP/ObliQA-XRef/resolve/{HF_REVISION}"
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
}
