"""Read the benchmark files into typed records."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from niyam.types import BenchmarkItem, Passage

# Left-to-right marks and similar invisible characters appear inside rule numbers
# in the source documents ("Rule ‎5.1.2"). They break citation matching.
_INVISIBLE = dict.fromkeys(map(ord, "‎‏​‪‬﻿"))


def clean_text(text: str) -> str:
    return text.translate(_INVISIBLE)


def _read_jsonl(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def load_corpus(corpus_dir: Path) -> list[Passage]:
    """All passages of the corpus, in file order."""
    return [
        Passage(
            pid=row["pid"],
            document_id=int(row["document_id"]),
            passage_id=str(row["passage_id"]),
            text=clean_text(row["text"]),
        )
        for row in _read_jsonl(corpus_dir / "passage_corpus.jsonl")
    ]


def load_items(corpus_dir: Path, split: str = "test") -> list[BenchmarkItem]:
    """Questions of one official split: train, dev or test."""
    if split not in {"train", "dev", "test"}:
        raise ValueError(f"split must be train, dev or test, not {split!r}")
    return [
        BenchmarkItem(
            item_id=row["item_id"],
            question=row["question"],
            expected_answer=row["expected_answer"],
            source_pid=row["source_passage_id"],
            target_pid=row["target_passage_id"],
            method=row.get("method", ""),
            difficulty_tier=row.get("difficulty_tier", ""),
            sampling_regime=row.get("sampling_regime", ""),
            persona=row.get("persona", ""),
            split=row.get("split", split),
            corpus=row.get("corpus", ""),
        )
        for row in _read_jsonl(corpus_dir / f"{split}.jsonl")
    ]


def load_qrels(corpus_dir: Path) -> dict[str, set[str]]:
    """TREC qrels: item id to the set of relevant passage ids."""
    qrels: dict[str, set[str]] = defaultdict(set)
    with (corpus_dir / "qrels.txt").open(encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) == 4 and int(parts[3]) > 0:
                qrels[parts[0]].add(parts[2])
    return dict(qrels)
