"""Rule history in one run, on an embedded graph with no network and no key.

    python -m niyam.temporal.demo

Loads three rules, amends one by a circular, reads the rule before and after the
effective date, lists what changed, lists the rules that cite the changed one, and
replays the rule as the graph knew it before the circular was recorded.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from niyam.graph.backend import MemoryBackend
from niyam.temporal.history import RuleHistory
from niyam.types import Passage, PathStep

RULES = [
    Passage(
        pid="rule-refund",
        document_id=3,
        passage_id="19.19.1",
        text=(
            "Subject to Rule 19.17.1, where an executed Payment Transaction was not "
            "authorised, the Payment Service Provider must refund the amount."
        ),
    ),
    Passage(
        pid="rule-notice",
        document_id=3,
        passage_id="19.17.1",
        text="A Payment Service User must notify the provider within 13 months of the debit.",
    ),
    Passage(
        pid="rule-redress",
        document_id=3,
        passage_id="19.17.2",
        text=(
            "Where the provider failed to give information, the user keeps the right to "
            "redress notwithstanding the time period in Rule 19.17.1."
        ),
    ),
]

# Citation edges as the graph build would write them from the text.
CITATIONS = [
    PathStep(
        from_pid="rule-refund", relation="REFERS_TO", to_pid="rule-notice", evidence="Rule 19.17.1"
    ),
    PathStep(
        from_pid="rule-redress",
        relation="REFERS_TO",
        to_pid="rule-notice",
        evidence="the time period in Rule 19.17.1",
    ),
]

AMENDED_TEXT = "A Payment Service User must notify the provider within 18 months of the debit."
EFFECTIVE = date(2025, 4, 1)
CIRCULAR = "Circular 7/2025"


def _label(passage: Passage) -> str:
    return f"Rule {passage.passage_id}"


def main() -> None:
    by_pid = {p.pid: p for p in RULES}
    with RuleHistory.local(passages=RULES) as history:
        print("1. Load three rules")
        for passage in RULES:
            version = history.register(passage)
            print(f"   {_label(passage)} v{version.version}: {passage.text}")

        mark = datetime.now(UTC)
        print(f"\n2. Amend Rule 19.17.1 by {CIRCULAR}, effective {EFFECTIVE}")
        result = history.amend("rule-notice", AMENDED_TEXT, EFFECTIVE, CIRCULAR)
        print(
            f"   new version v{result.version} replaces v{result.previous_version}; "
            f"graph warnings: {', '.join(result.warnings) or 'none'}"
        )

        print("\n3. How long does the user have to notify the provider?")
        for day in (date(2025, 3, 31), date(2025, 4, 1)):
            version = history.version_as_of("rule-notice", day)
            print(f"   as of {day}: v{version.version} ({version.source}): {version.text}")

        print("\n4. History of Rule 19.17.1")
        for version in history.history("rule-notice"):
            until = version.effective_until.date() if version.effective_until else "now"
            replaced = f", replaced by v{version.superseded_by}" if version.superseded_by else ""
            print(
                f"   v{version.version} {version.effective_from.date()} to {until} "
                f"[{version.status}] {version.source}{replaced}"
            )

        print("\n5. What changed in effect between 2025-01-01 and 2025-06-30")
        for change in history.changes(date(2025, 1, 1), date(2025, 6, 30)).changes:
            print(f"   Rule {change.passage_id} v{change.previous_version} -> v{change.version}")
            print(f"     effective {change.effective_date.date()} by {change.source}")
            print(f"     before: {change.old_text}")
            print(f"     after:  {change.new_text}")

        recorded = history.changes(mark, by="recorded")
        print("\n   What the graph recorded since step 1 (graph.diff):")
        for change in recorded.changes:
            print(f"     added Rule {change.passage_id} v{change.version}")
        for pid, version in recorded.retired:
            print(f"     retired Rule {by_pid[pid].passage_id} v{version}")

        print("\n6. Rules that cite Rule 19.17.1 and must be reviewed")
        for hit in history.impact("rule-notice", MemoryBackend(CITATIONS), hops=2):
            step = hit.path[0]
            print(f"   Rule {hit.passage_id} (hops {hit.hops}) cites it as \"{step.evidence}\"")

        print("\n7. Audit replay: the text in force on 2025-06-01, as known at two moments")
        day = date(2025, 6, 1)
        for label, known in (("before the circular was recorded", mark), ("now", None)):
            replay = history.replay("rule-notice", day, known or datetime.now(UTC))
            version = replay.version
            print(f"   known {label}: v{version.version} ({replay.basis}): {version.text}")
        print("   Timeline of Rule 19.17.1 (graph.diff(...).timeline()):")
        for entry in history.timeline("rule-notice"):
            what = f"v{entry.version} {entry.source}" if entry.version else entry.record_id
            print(f"     {entry.at:%H:%M:%S.%f} {entry.change}: {what}")


if __name__ == "__main__":
    main()
