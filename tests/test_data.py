from __future__ import annotations

import hashlib

import httpx
import pytest

from niyam.data.download import ChecksumError, fetch, sha256_of
from niyam.data.loaders import clean_text, load_corpus, load_items, load_qrels
from niyam.data.sources import SOURCES, SourceFile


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
