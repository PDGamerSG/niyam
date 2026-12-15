"""Read-only citation extraction against a small in-memory corpus."""

import pytest
from fastapi.testclient import TestClient

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.data import load_corpus
from niyam.types import Passage

CLAUSE = "A person shall keep records.\n" * 12


@pytest.fixture
def client(corpus_dir, monkeypatch):
    corpus = load_corpus(corpus_dir) + [
        Passage(pid="heading", document_id=17, passage_id="Part 6.Chapter 1.58.", text="Scope"),
        Passage(pid="clause", document_id=17, passage_id="Part 6.Chapter 1.58.(1)", text=CLAUSE),
        Passage(
            pid="terms",
            document_id=7,
            passage_id="1.1",
            text='“Payment Service” means a service.\n"Payment Service User" means a user.',
        ),
    ]
    services = Services(passages=corpus)
    monkeypatch.setitem(app.dependency_overrides, get_services, lambda: services)
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize("path", ["/extract", "/api/extract"])
def test_local_citation_needs_no_write_key(client, monkeypatch, path):
    monkeypatch.setenv("NIYAM_API_KEY", "write-key")
    text = "Subject to Rule 19.17.1"
    response = client.post(path, json={"text": text, "document": "COBS"})
    assert response.status_code == 200
    body = response.json()
    assert body["counts"] == {"mentions": 1, "resolved": 1, "unresolved": 0}
    assert body["note"]
    [mention] = body["mentions"]
    assert mention["resolved"] is True
    assert text[mention["start"] : mention["end"]] == mention["citation"] == "Rule 19.17.1"
    assert mention["targets"] == [
        {
            "pid": "p-time",
            "label": "COBS 19.17.1",
            "quote": client.get("/passages/p-time").json()["text"],
            "confidence": 1.0,
            "resolver": "rule",
        }
    ]
    assert client.get("/passages/playground").status_code == 404
    assert client.post("/amendments", json={}).status_code == 401


def test_cross_book_and_unresolved(client):
    text = "  📄 See section 58 of FSMR.\nSee Rule 99.99.99."
    body = client.post("/extract", json={"text": text, "document_id": 3}).json()
    assert body["counts"] == {"mentions": 2, "resolved": 1, "unresolved": 1}
    section, missing = body["mentions"]
    assert section["citation"] == "section 58 of FSMR"
    assert section["resolved"] is True
    heading, clause = section["targets"]
    assert heading["pid"] == "heading"
    assert clause["label"] == "FSMR Part 6.Chapter 1.58.(1)"
    assert clause["quote"] == CLAUSE[:300]
    assert clause["confidence"] == 0.85
    assert missing["citation"] == "Rule 99.99.99"
    assert missing["resolved"] is False
    assert missing["targets"] == []
    assert missing["reason"]
    for item in body["mentions"]:
        assert text[item["start"] : item["end"]] == item["citation"]


def test_no_source_book_and_inferred_section(client):
    text = "Rule 19.17.1. COBS Rule 19.17.1. Section 58."
    local, named, inferred = client.post("/extract", json={"text": text}).json()["mentions"]
    assert not local["resolved"]
    assert "rulebook" in local["reason"]
    assert named["targets"][0]["pid"] == "p-time"
    assert inferred["targets"][0]["confidence"] == 0.8


def test_repeated_ranges_keep_their_own_offsets(client):
    phrase = "Rules 19.17.1 to 19.17.3"
    text = f"{phrase}. Again, {phrase}."
    body = client.post("/extract", json={"text": text, "document": "cobs"}).json()
    assert body["counts"] == {"mentions": 6, "resolved": 4, "unresolved": 2}
    assert [m["start"] for m in body["mentions"]] == [0] * 3 + [text.rindex(phrase)] * 3
    assert body["mentions"][1]["targets"][0]["pid"] == "p-tgt"
    for item in body["mentions"]:
        assert text[item["start"] : item["end"]] == item["citation"] == phrase


def test_terms_match_exact_spans_and_local_definitions_do_not_persist(client):
    text = "“New Term” means a Payment Service User. New Term excludes a payment service."
    terms = client.post("/extract", json={"text": text}).json()["defined_terms"]
    assert [(t["term"], t["defined_here"], t["defining_pids"]) for t in terms] == [
        ("New Term", True, []),
        ("Payment Service User", False, ["terms"]),
        ("New Term", False, []),
    ]
    for term in terms:
        assert text[term["start"] : term["end"]] == term["term"]
    assert client.post("/extract", json={"text": "New Term"}).json()["defined_terms"] == []


@pytest.mark.parametrize("text", ["", "x" * 6001], ids=["empty", "too-long"])
def test_invalid_length(client, text):
    assert client.post("/extract", json={"text": text}).status_code == 422


@pytest.mark.parametrize("length", [1, 6000])
def test_valid_length_without_matches(client, length):
    body = client.post("/extract", json={"text": "x" * length}).json()
    assert body["mentions"] == body["defined_terms"] == []
    assert body["counts"] == {"mentions": 0, "resolved": 0, "unresolved": 0}


@pytest.mark.parametrize(
    "context",
    [{"document": "missing"}, {"document_id": 999}, {"document": "GEN", "document_id": 3}],
)
def test_invalid_source_book(client, context):
    assert client.post("/extract", json={"text": "Rule 19.17.1", **context}).status_code == 422


def test_limit_per_client_is_independent_of_daily_model_cap(client, monkeypatch):
    monkeypatch.setenv("NIYAM_ASK_PER_MINUTE", "2")
    monkeypatch.setenv("NIYAM_ASK_DAILY_LIMIT", "1")
    body = {"text": "COBS 19.17.1"}

    def post(ip):
        return client.post("/extract", json=body, headers={"X-Forwarded-For": ip}).status_code

    assert [post("192.0.2.1") for _ in range(3)] == [200, 200, 429]
    assert post("192.0.2.2") == 200


def test_range_beyond_integer_limit_returns_validation_error(client):
    text = "Rules 1 to " + "9" * 5000
    assert client.post("/extract", json={"text": text}).status_code == 422
