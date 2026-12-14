from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import PASSAGES

from niyam.graph.backend import MemoryBackend
from niyam.temporal import RuleHistory, UnknownRule
from niyam.types import Passage, PathStep

CORPUS = [Passage(**row) for row in PASSAGES]
EDGES = [
    PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-tgt", evidence="Rules 19.17.2"),
    PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-time", evidence="Rules 19.17.1"),
    PathStep(from_pid="p-tgt", relation="REFERS_TO", to_pid="p-time", evidence="Rule 19.17.1"),
    PathStep(from_pid="p-other", relation="REFERS_TO", to_pid="p-src", evidence="Rule 19.19.1"),
]
NEW_TEXT = "A Payment Service User must notify the provider within 18 months."


@pytest.fixture
def history():
    with RuleHistory.local(passages=CORPUS) as h:
        yield h


def test_unamended_rule_reads_from_the_corpus(history):
    (only,) = history.history("p-time")
    assert only.version == 1
    assert only.recorded is False
    assert "13 months" in only.text
    assert history.version_as_of("p-time", "2020-01-01").text == only.text


def test_unknown_rule(history):
    with pytest.raises(UnknownRule):
        history.history("nope")
    with pytest.raises(UnknownRule):
        history.amend("nope", "text", date(2025, 1, 1), "Circular 1")


def test_amend_supersedes_and_keeps_the_old_version(history):
    result = history.amend("p-time", NEW_TEXT, date(2025, 4, 1), "Circular 7/2025")
    assert result.version == 2
    assert result.previous_version == 1
    assert result.superseded is True
    assert "relation_superseded" in result.warnings
    assert result.passage_id == "19.17.1"

    old, new = history.history("p-time")
    assert (old.version, new.version) == (1, 2)
    assert old.status == "superseded"
    assert old.superseded_by == 2
    assert old.effective_until == datetime(2025, 4, 1, tzinfo=UTC)
    assert new.status == "in_force"
    assert new.previous_version == 1
    assert new.source == "Circular 7/2025"


def test_as_of_before_and_after_the_effective_date(history):
    history.amend("p-time", NEW_TEXT, date(2025, 4, 1), "Circular 7/2025")
    assert "13 months" in history.version_as_of("p-time", date(2025, 3, 31)).text
    assert "18 months" in history.version_as_of("p-time", date(2025, 4, 1)).text
    assert history.current("p-time").version == 2
    assert history.version_as_of("p-time", date(1969, 12, 31)) is None


def test_scheduled_amendment_is_not_current_yet(history):
    later = (datetime.now(UTC) + timedelta(days=60)).date()
    history.amend("p-time", NEW_TEXT, later, "Circular 9/2026")
    assert history.current("p-time").version == 1
    assert history.version_as_of("p-time", later).version == 2
    assert history.history("p-time")[-1].status == "scheduled"


def test_backdated_amendment_lands_between_versions(history):
    history.amend("p-time", NEW_TEXT, date(2025, 4, 1), "Circular 7/2025")
    history.amend("p-time", "Notify within 15 months.", date(2024, 1, 1), "Circular 2/2024")
    assert history.version_as_of("p-time", date(2023, 6, 1)).version == 1
    assert history.version_as_of("p-time", date(2024, 6, 1)).version == 3
    assert history.version_as_of("p-time", date(2025, 6, 1)).version == 2


def test_changes_by_effective_date(history):
    history.amend("p-time", NEW_TEXT, date(2025, 4, 1), "Circular 7/2025")
    history.amend("p-other", "Capital must be kept at all times.", date(2025, 9, 1), "Notice 3")
    window = history.changes(date(2025, 1, 1), date(2025, 6, 30))
    (change,) = window.changes
    assert change.pid == "p-time"
    assert change.kind == "amended"
    assert "13 months" in change.old_text
    assert "18 months" in change.new_text
    assert history.changes(date(2026, 1, 1), date(2026, 12, 31)).changes == []


def test_changes_by_recorded_time_use_graph_diff(history):
    history.register(CORPUS[2])
    mark = datetime.now(UTC)
    history.amend("p-time", NEW_TEXT, date(2025, 4, 1), "Circular 7/2025")
    window = history.changes(mark, by="recorded")
    assert [(c.pid, c.version) for c in window.changes] == [("p-time", 2)]
    assert window.retired == [("p-time", 1)]


def test_changes_rejects_reversed_window(history):
    with pytest.raises(ValueError):
        history.changes(date(2025, 2, 1), date(2025, 1, 1))


def test_impact_one_and_two_hops(history):
    backend = MemoryBackend(EDGES)
    direct = history.impact("p-time", backend, hops=1)
    assert sorted(r.pid for r in direct) == ["p-src", "p-tgt"]
    assert all(r.hops == 1 and len(r.path) == 1 for r in direct)

    two = history.impact("p-time", backend, hops=2)
    other = next(r for r in two if r.pid == "p-other")
    assert other.hops == 2
    walked = [(s.from_pid, s.to_pid) for s in other.path]
    assert walked == [("p-other", "p-src"), ("p-src", "p-time")]
    assert other.passage_id == "2.1"

    with pytest.raises(ValueError):
        history.impact("p-time", backend, hops=3)


def test_amend_validates_input(history):
    with pytest.raises(ValueError):
        history.amend("p-time", "  ", date(2025, 1, 1), "Circular 1")
    with pytest.raises(ValueError):
        history.amend("p-time", "text", date(2025, 1, 1), "")
