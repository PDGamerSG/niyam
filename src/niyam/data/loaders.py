"""Read the benchmark files into typed records."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from niyam.types import BenchmarkItem, Passage, RetrievalItem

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


# Retrieval-only datasets over the same ADGM corpus: dataset -> split -> file.
GENERAL_FILES: dict[str, dict[str, str]] = {
    "obliqa": {"dev": "ObliQA_dev.json", "test": "ObliQA_test.json"},
    "obliqa-mp": {
        "dev": "ObliQA_MultiPassage_val.json",
        "test": "ObliQA_MultiPassage_test.json",
    },
}
DATASETS = ("obliqa-xref", "obliqa", "obliqa-mp")


@dataclass
class MappedSplit:
    """Questions whose gold passages were all found in the corpus, and how."""

    items: list[RetrievalItem]
    total: int = 0
    unmapped: list[str] = field(default_factory=list)
    by_text: int = 0
    by_address: int = 0
    by_id: int = 0

    def counts(self) -> dict:
        return {
            "questions_in_file": self.total,
            "questions_mapped": len(self.items),
            "questions_unmapped": len(self.unmapped),
            "unmapped_ids": self.unmapped,
            "passages_mapped_by_text": self.by_text,
            "passages_mapped_by_address": self.by_address,
            "passages_given_as_pids": self.by_id,
        }


def normalise(text: str) -> str:
    """Compare passage texts without invisible marks, spacing or case."""
    return " ".join(clean_text(text).split()).casefold()


def _address(document_id, passage_id) -> tuple[int, str]:
    return int(document_id), str(passage_id).strip().rstrip(".")


class PassageMapper:
    """Find the corpus pid of a passage quoted by another dataset.

    Match on normalised text first. The same text can occur at several addresses;
    then prefer the pid at the quoted address, else the first in corpus order.
    Without a text match, fall back to a unique (document id, passage id) address,
    ignoring a trailing period.
    """

    def __init__(self, passages: list[Passage]):
        self.by_text: dict[str, list[Passage]] = defaultdict(list)
        self.by_address: dict[tuple[int, str], list[str]] = defaultdict(list)
        for passage in passages:
            self.by_text[normalise(passage.text)].append(passage)
            self.by_address[_address(passage.document_id, passage.passage_id)].append(passage.pid)

    def find(self, document_id, passage_id, text: str) -> tuple[str | None, str]:
        try:
            address = _address(document_id, passage_id)
        except (TypeError, ValueError):
            address = None
        matches = self.by_text.get(normalise(text or ""), [])
        if matches:
            for passage in matches:
                if _address(passage.document_id, passage.passage_id) == address:
                    return passage.pid, "text"
            return matches[0].pid, "text"
        pids = self.by_address.get(address, []) if address else []
        if len(pids) == 1:
            return pids[0], "address"
        return None, ""


def load_general_items(
    data_dir: Path, dataset: str, split: str, passages: list[Passage]
) -> MappedSplit:
    """Questions of ObliQA, ObliQA-MP or ObliQA-XRef with gold pids in the corpus.

    A question is left out, and listed in `unmapped`, when any of its gold
    passages cannot be found or the record is malformed.
    """
    if split not in {"dev", "test"}:
        raise ValueError(f"split must be dev or test, not {split!r}")
    if dataset == "obliqa-xref":
        items = load_items(data_dir / "adgm", split)
        return MappedSplit(
            items=[
                RetrievalItem(
                    item_id=item.item_id,
                    question=item.question,
                    gold_pids=item.gold_pids,
                    dataset=dataset,
                    split=split,
                )
                for item in items
            ],
            total=len(items),
            by_id=2 * len(items),
        )
    if dataset not in GENERAL_FILES:
        raise KeyError(f"unknown dataset {dataset!r}; known: {list(DATASETS)}")
    path = data_dir / dataset / GENERAL_FILES[dataset][split]
    rows = json.loads(path.read_text(encoding="utf-8"))
    mapper = PassageMapper(passages)
    result = MappedSplit(items=[], total=len(rows))
    for n, row in enumerate(rows):
        item_id = str(row.get("QuestionID") or f"row-{n}") if isinstance(row, dict) else f"row-{n}"
        quoted = row.get("Passages") if isinstance(row, dict) else None
        question = row.get("Question") if isinstance(row, dict) else None
        if not isinstance(question, str) or not question.strip() or not quoted:
            result.unmapped.append(item_id)
            continue
        gold, how = [], []
        for passage in quoted:
            if not isinstance(passage, dict):
                break
            pid, kind = mapper.find(
                passage.get("DocumentID"), passage.get("PassageID"), passage.get("Passage", "")
            )
            if pid is None:
                break
            gold.append(pid)
            how.append(kind)
        if len(gold) != len(quoted):
            result.unmapped.append(item_id)
            continue
        result.by_text += how.count("text")
        result.by_address += how.count("address")
        result.items.append(
            RetrievalItem(
                item_id=item_id,
                question=question.strip(),
                gold_pids=tuple(dict.fromkeys(gold)),
                dataset=dataset,
                split=split,
            )
        )
    return result
