from __future__ import annotations

import json
from pathlib import Path

import pytest

PASSAGES = [
    {
        "pid": "p-src",
        "document_id": 3,
        "passage_id": "19.19.1.(1)",
        "text": (
            "Subject to Rules 19.17.1 and 19.17.2, where an executed Payment Transaction was "
            "not authorised, the Payment Service Provider must refund the amount."
        ),
    },
    {
        "pid": "p-tgt",
        "document_id": 3,
        "passage_id": "19.17.2",
        "text": (
            "Where the Payment Service Provider has failed to provide information, the Payment "
            "Service User is entitled to redress notwithstanding the time period in Rule 19.17.1."
        ),
    },
    {
        "pid": "p-time",
        "document_id": 3,
        "passage_id": "19.17.1",
        "text": "A Payment Service User must notify the provider within 13 months.",
    },
    {
        "pid": "p-other",
        "document_id": 7,
        "passage_id": "2.1",
        "text": "An Authorised Person must maintain adequate capital resources at all times.",
    },
]



@pytest.fixture(autouse=True)
def hermetic_environment(monkeypatch):
    """Unit tests never reach a real HydraDB node or a real API key.

    Environment variables win over a developer's local .env file.
    """
    from niyam.config import get_settings

    monkeypatch.setenv("NIYAM_HYDRADB_URI", "bolt://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("SARVAM_API_KEY", "")
    monkeypatch.delenv("NIYAM_API_KEY", raising=False)
    monkeypatch.setenv("NIYAM_ASK_PER_MINUTE", "0")
    monkeypatch.delenv("NIYAM_ASK_DAILY_LIMIT", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


ITEM = {
    "item_id": "q1",
    "question": "May the user still pursue redress after the time limit?",
    "expected_answer": "Yes. The user keeps the right to redress and the provider must refund.",
    "source_passage_id": "p-src",
    "target_passage_id": "p-tgt",
    "method": "SCHEMA",
    "difficulty_tier": "challenging",
    "split": "test",
    "corpus": "adgm",
}


@pytest.fixture
def corpus_dir(tmp_path: Path) -> Path:
    """A four-passage corpus with one question, in the benchmark's file layout."""
    root = tmp_path / "adgm"
    root.mkdir()
    (root / "passage_corpus.jsonl").write_text(
        "\n".join(json.dumps(row) for row in PASSAGES) + "\n", encoding="utf-8"
    )
    for split in ("train", "dev", "test"):
        (root / f"{split}.jsonl").write_text(
            json.dumps({**ITEM, "split": split}) + "\n", encoding="utf-8"
        )
    (root / "qrels.txt").write_text("q1 Q0 p-src 1\nq1 Q0 p-tgt 1\n", encoding="utf-8")
    return root
