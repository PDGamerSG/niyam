from __future__ import annotations

import hashlib
import json

import httpx
import pytest

from niyam.data.download import ChecksumError, fetch, sha256_of
from niyam.data.loaders import (
    PassageMapper,
    clean_text,
    load_corpus,
    load_general_items,
    load_items,
    load_qrels,
)
from niyam.data.sources import SOURCES, SourceFile
from niyam.types import Passage


def test_load_corpus(corpus_dir):
    passages = load_corpus(corpus_dir)
    assert [p.pid for p in passages] == ["p-src", "p-tgt", "p-time", "p-other"]
    assert passages[0].document_id == 3
    assert passages[0].passage_id == "19.19.1.(1)"


def test_load_items_and_gold_pair(corpus_dir):
    (item,) = load_items(corpus_dir, "test")
    assert item.gold_pids == ("p-src", "p-tgt")
    assert item.split == "test"


def test_load_items_rejects_unknown_split(corpus_dir):
    with pytest.raises(ValueError):
        load_items(corpus_dir, "holdout")


def test_load_qrels(corpus_dir):
    assert load_qrels(corpus_dir) == {"q1": {"p-src", "p-tgt"}}


def test_clean_text_drops_invisible_marks():
    assert clean_text("Rule ‎5.1.2") == "Rule 5.1.2"


def test_sources_are_pinned():
    for files in SOURCES.values():
        for source in files:
            assert len(source.sha256) == 64
            assert "/main/" not in source.url


def _client(body: bytes) -> httpx.Client:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
    return httpx.Client(transport=transport)


def test_fetch_verifies_hash(tmp_path):
    body = b'{"pid": "x"}\n'
    source = SourceFile("f.jsonl", "https://example.test/f.jsonl", hashlib.sha256(body).hexdigest())
    path = fetch(source, tmp_path, _client(body))
    assert sha256_of(path) == source.sha256


def test_fetch_rejects_wrong_hash(tmp_path):
    source = SourceFile("f.jsonl", "https://example.test/f.jsonl", "0" * 64)
    with pytest.raises(ChecksumError):
        fetch(source, tmp_path, _client(b"tampered"))
    assert not (tmp_path / "f.jsonl").exists()


def write_obliqa(corpus_dir, name="obliqa", file="ObliQA_test.json"):
    """ObliQA-style questions over the fixture corpus, with the problems the real files have."""
    lines = (corpus_dir / "passage_corpus.jsonl").read_text(encoding="utf-8").splitlines()
    by_pid = {row["pid"]: row for row in map(json.loads, lines)}

    def quote(pid, text=None, passage_id=None):
        row = by_pid[pid]
        return {
            "DocumentID": row["document_id"],
            "PassageID": passage_id or row["passage_id"],
            "Passage": row["text"] if text is None else text,
        }

    rows = [
        {
            "QuestionID": "q-text",
            "Question": "Capital?",
            "Passages": [quote("p-other", "  An Authorised Person‎ must maintain adequate\n"
                               "capital resources at all times. ")],
        },
        {
            "QuestionID": "q-address",
            "Question": "Notice period?",
            "Passages": [quote("p-time", "corrupted text", "19.17.1.")],
        },
        {
            "QuestionID": "q-two",
            "Question": "Refund and redress?",
            "Passages": [quote("p-src"), quote("p-tgt")],
        },
        {
            "QuestionID": "q-missing",
            "Question": "Unknown?",
            "Passages": [{"DocumentID": 99, "PassageID": "1", "Passage": "nothing like it"}],
        },
        {"QuestionID": "q-broken", "Question": None, "Passages": []},
    ]
    folder = corpus_dir.parent / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / file).write_text(json.dumps(rows), encoding="utf-8")
    return rows


def test_general_items_map_by_text_then_address(corpus_dir):
    write_obliqa(corpus_dir)
    passages = load_corpus(corpus_dir)
    mapped = load_general_items(corpus_dir.parent, "obliqa", "test", passages)
    assert [item.item_id for item in mapped.items] == ["q-text", "q-address", "q-two"]
    assert [item.gold_pids for item in mapped.items] == [
        ("p-other",),
        ("p-time",),
        ("p-src", "p-tgt"),
    ]
    assert mapped.unmapped == ["q-missing", "q-broken"]
    counts = mapped.counts()
    assert counts["questions_in_file"] == 5
    assert counts["passages_mapped_by_text"] == 3
    assert counts["passages_mapped_by_address"] == 1
    assert mapped.items[0].dataset == "obliqa" and mapped.items[0].split == "test"


def test_general_items_for_obliqa_xref_and_bad_arguments(corpus_dir):
    passages = load_corpus(corpus_dir)
    mapped = load_general_items(corpus_dir.parent, "obliqa-xref", "dev", passages)
    assert mapped.items[0].gold_pids == ("p-src", "p-tgt")
    assert mapped.counts()["passages_given_as_pids"] == 2
    with pytest.raises(ValueError):
        load_general_items(corpus_dir.parent, "obliqa", "train", passages)
    with pytest.raises(KeyError):
        load_general_items(corpus_dir.parent, "other", "dev", passages)


def test_mapper_prefers_the_quoted_address_for_repeated_text():
    passages = [
        Passage(pid="a", document_id=1, passage_id="1.1", text="Same text."),
        Passage(pid="b", document_id=2, passage_id="4.2", text="Same  text."),
    ]
    mapper = PassageMapper(passages)
    assert mapper.find(2, "4.2", "same text.") == ("b", "text")
    assert mapper.find(5, "9", "same text.") == ("a", "text")
    assert mapper.find(2, "4.2.", "other") == ("b", "address")
    assert mapper.find("x", None, "other") == (None, "")


def test_general_sources_are_pinned_dev_and_test_only():
    for name in ("obliqa", "obliqa-mp"):
        files = [source.name for source in SOURCES[name]]
        assert len(files) == 2 and not any("train" in f for f in files)
        assert all("/resolve/" in s.url and "/main/" not in s.url for s in SOURCES[name])
