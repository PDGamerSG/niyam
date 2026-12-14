"""Audit replay: a rule's text on a past date, as the graph knew it at a past moment."""

from __future__ import annotations

import time
from datetime import UTC, date, datetime

import pytest
from conftest import PASSAGES

from niyam.temporal import RuleHistory, UnknownRule
from niyam.types import Passage

CORPUS = [Passage(**row) for row in PASSAGES]
JUNE = date(2025, 6, 1)


def _mark() -> datetime:
    time.sleep(0.01)
    moment = datetime.now(UTC)
    time.sleep(0.01)
    return moment


@pytest.fixture
def history():
    with RuleHistory.local(passages=CORPUS) as h:
        yield h


def test_replay_follows_what_was_known_at_each_moment(history):
    before = _mark()
    history.amend("p-time", "Notify within 18 months.", date(2025, 4, 1), "Circular 7/2025")
    after_amendment = _mark()
    history.amend("p-time", "Notify within 15 months.", date(2025, 5, 1), "Correction 2/2025")

    first = history.replay("p-time", JUNE, before)
    assert first.basis == "corpus"
    assert "13 months" in first.version.text
    assert first.changed_since is True
    assert "15 months" in first.now.text

    middle = history.replay("p-time", JUNE, after_amendment)
    assert middle.basis == "graph"
    assert (middle.version.version, middle.version.source) == (2, "Circular 7/2025")
    assert middle.version.effective_until is None  # the correction came later

    latest = history.replay("p-time", JUNE, datetime.now(UTC))
    assert latest.version.version == 3
    assert latest.changed_since is False

    early = history.replay("p-time", date(2025, 4, 15), datetime.now(UTC))
    assert "18 months" in early.version.text


def test_replay_of_an_unamended_rule_and_before_any_text(history):
    replay = history.replay("p-tgt", JUNE, datetime.now(UTC))
    assert replay.basis == "corpus" and replay.changed_since is False
    none = history.replay("p-tgt", date(1960, 1, 1), datetime.now(UTC))
    assert none.basis == "none" and none.version is None
    with pytest.raises(UnknownRule):
        history.replay("nope", JUNE, datetime.now(UTC))


def test_timeline_lists_recorded_changes(history):
    assert history.timeline("p-time") == []
    history.amend("p-time", "Notify within 18 months.", date(2025, 4, 1), "Circular 7/2025")
    entries = history.timeline("p-time")
    changes = [(e.change, e.version) for e in entries]
    assert ("entity_created", None) in changes
    assert ("relation_added", 1) in changes and ("relation_added", 2) in changes
    assert ("relation_retired", 1) in changes
    added = next(e for e in entries if e.change == "relation_added" and e.version == 2)
    assert added.source == "Circular 7/2025"
    assert added.effective_date == datetime(2025, 4, 1, tzinfo=UTC)
    assert "18 months" in added.text
    assert entries == sorted(entries, key=lambda e: e.at)
    with pytest.raises(UnknownRule):
        history.timeline("nope")
