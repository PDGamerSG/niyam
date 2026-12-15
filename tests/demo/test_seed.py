"""The demo seed on an embedded Kuzu graph built from the passages that seed.json names."""

from __future__ import annotations

import copy
import os
from pathlib import Path

import pytest

from niyam.demo import seed as demo
from niyam.graph.schema import extract
from niyam.temporal import RuleHistory
from niyam.trust import applicability, obligations, review, watchlist
from niyam.trust.applicability import document_id
from niyam.trust.service import open_graph
from niyam.types import Passage

DATA = demo.load()


def _rule(label: str) -> tuple[int, str]:
    """("COBS", "19.7.4") from "COBS 19.7.4"; other labels get document 19."""
    name, _, number = label.partition(" ")
    try:
        return document_id(name), number or label
    except ValueError:
        return 19, label


def _passages(data: dict) -> dict[str, Passage]:
    """One short passage per pid in the seed. Obligation passages hold the quotes, so
    the quote check passes, and amended rules hold some text to amend."""
    labels: dict[str, str] = {}
    for kind in demo.KINDS:
        for item in data.get(kind, []):
            if "pid" in item:
                labels[item["pid"]] = item.get("rule", item["pid"])
            if "from_pid" in item:
                src, _, dst = item["rule"].partition(" -> ")
                labels[item["from_pid"]] = src
                labels[item["to_pid"]] = dst
    quotes = {
        item["pid"]: " ".join(ob["quote"] for ob in item["items"])
        for item in data.get("obligations", [])
    }
    out = {}
    for pid, label in labels.items():
        doc, number = _rule(label)
        text = quotes.get(pid) or f"Test text for passage {pid}."
        out[pid] = Passage(pid=pid, document_id=doc, passage_id=number, text=text)
    return out


def _graph(folder: Path, passages: dict[str, Passage], data: dict):
    graph = open_graph(local=folder / "graph.kuzu")
    facts = extract(list(passages.values()))
    graph.insert.facts({"entities": facts.entities})
    graph.insert.facts({"relations": facts.relations})
    links = [
        {
            "from_entity": "passage:" + item["from_pid"],
            "type": "REFERS_TO",
            "to_entity": "passage:" + item["to_pid"],
            "properties": {
                "evidence": item["citation"],
                "citation": item["citation"],
                "resolver": "rule",
                "confidence": 0.5,
            },
        }
        for item in data.get("reviews", [])
    ]
    graph.insert.facts({"relations": links})
    return graph


@pytest.fixture
def world(tmp_path):
    passages = _passages(DATA)
    graph = _graph(tmp_path, passages, DATA)
    history = RuleHistory.local(passages=passages)
    try:
        yield graph, history, passages
    finally:
        history.close()
        graph.close()


def test_seed_json_is_labelled_as_demo_data():
    assert demo.label_problems(DATA) == []
    assert DATA["firm"] == demo.FIRM
    reviewers = {
        item["reviewer"] for kind in demo.KINDS for item in DATA[kind] if "reviewer" in item
    }
    assert reviewers and all(name.endswith(" (demo)") for name in reviewers)
    assert {a["source"] for a in DATA["amendments"]} == {demo.AMENDMENT_SOURCE}
    bad = copy.deepcopy(DATA)
    bad["assessments"][0]["reviewer"] = "Asha Rao"
    with pytest.raises(ValueError, match="demo"):
        demo.seed(None, None, {}, bad)


def test_seed_writes_each_kind_then_nothing(world):
    graph, history, passages = world
    report = demo.seed(graph, history, passages)
    for kind in demo.KINDS:
        assert report.written[kind] == len(DATA[kind]), kind
        assert report.skipped[kind] == 0, kind
    assert report.notes == []

    # Applicability: superseded, withdrawn and stale records show in history.
    reg = applicability.register(graph, rule_history=history, passages=passages)
    withdrawn = {w["pid"] for w in DATA["withdrawals"]}
    assessed = {a["pid"] for a in DATA["assessments"]}
    assert {a.pid for a in reg.items} == assessed - withdrawn
    assert all(a.reviewer.endswith(" (demo)") for a in reg.items)
    stale = [a for a in reg.items if a.stale]
    assert len(stale) == 1
    assert demo.AMENDMENT_SOURCE in (stale[0].stale_reason or "")
    for item in DATA["reassessments"]:
        found = applicability.history(graph, item["pid"], history, passages)
        assert [a.status for a in found.history] == ["completed", "active"]
        assert found.current.supersedes == found.history[0].id
    for item in DATA["withdrawals"]:
        found = applicability.history(graph, item["pid"], history, passages)
        assert found.current is None
        assert found.history[-1].status == "reversed"
        assert found.history[-1].withdrawn_reason == item["reason"]

    # Obligations, reviews, amendments and the watchlist.
    stored = obligations.register(graph, limit=1000)
    assert len(stored) == sum(len(item["items"]) for item in DATA["obligations"])
    for item in DATA["reviews"]:
        record = review.citation(graph, item["from_pid"], item["to_pid"])
        assert record.status == ("approved" if item["decision"] == "approve" else "rejected")
    for item in DATA["amendments"]:
        assert history.current(item["pid"]).source == demo.AMENDMENT_SOURCE
    watched = {(w.reviewer, w.pid) for w in watchlist.watches(graph)}
    assert watched == {(w["reviewer"], w["pid"]) for w in DATA["watchlist"]}
    assert len({w["pid"] for w in DATA["watchlist"]}) == 5

    again = demo.seed(graph, history, passages)
    assert again.total_written == 0
    for kind in demo.KINDS:
        assert again.skipped[kind] == len(DATA[kind]), kind
    assert len(obligations.register(graph, limit=1000)) == len(stored)


def test_missing_rules_and_links_are_skipped(world):
    graph, history, passages = world
    data = copy.deepcopy(DATA)
    gone = data["assessments"][0]["pid"]
    unknown = "no-such-passage"
    data["assessments"].append({**data["assessments"][1], "pid": unknown, "rule": "COBS 0.0"})
    data["reviews"].append({**data["reviews"][0], "to_pid": data["reviews"][1]["from_pid"]})
    data["amendments"].append({**data["amendments"][0], "pid": unknown})
    data["watchlist"].append({**data["watchlist"][0], "pid": unknown})
    data["obligations"].append({**data["obligations"][0], "pid": unknown})
    passages = {pid: p for pid, p in passages.items() if pid != gone}

    report = demo.seed(graph, history, passages, data)
    assert report.skipped["assessments"] == 2
    assert report.skipped["reviews"] == 1
    assert report.skipped["amendments"] == 1
    assert report.skipped["watchlist"] == 1
    assert report.skipped["obligations"] >= 1
    assert any("not in the corpus" in note for note in report.notes)
    assert any("citation link is not in the graph" in note for note in report.notes)
    assert report.written["assessments"] == len(DATA["assessments"]) - 1


def test_obligation_quotes_are_still_checked(world):
    graph, history, passages = world
    data = {k: [] for k in demo.KINDS}
    item = copy.deepcopy(DATA["obligations"][0])
    item["items"][0]["quote"] = "words that are not in the passage"
    data["obligations"] = [item]
    report = demo.seed(graph, history, passages, data)
    assert report.written["obligations"] == 0
    assert any("quote is not in the passage text" in note for note in report.notes)


@pytest.mark.live
def test_seed_json_matches_the_real_corpus():
    """Every pid exists, every reviewed link is one the resolver makes, and every
    obligation quote is in its passage. Needs the corpus in NIYAM_DATA_DIR."""
    from niyam.config import get_settings
    from niyam.data import load_corpus
    from niyam.trust.review import uncertain_edges_from_text

    corpus_dir = get_settings().corpus_dir
    if not (corpus_dir / "passage_corpus.jsonl").exists() and not os.getenv("NIYAM_DATA_DIR"):
        pytest.skip("corpus not downloaded")
    passages = {p.pid: p for p in load_corpus(corpus_dir)}
    for kind in demo.KINDS:
        for item in DATA[kind]:
            for key in ("pid", "from_pid", "to_pid"):
                if key in item:
                    assert item[key] in passages, (kind, item[key])
    links = {(q.from_pid, q.to_pid) for q in uncertain_edges_from_text(passages.values())}
    for item in DATA["reviews"]:
        assert (item["from_pid"], item["to_pid"]) in links
    for item in DATA["obligations"]:
        found = obligations.validate(passages[item["pid"]], item["items"])
        assert found.rejected == [] and len(found.obligations) == len(item["items"])
