"""Completed events are counted independently of capacity evidence."""

from typing import Any

from impact_framework.counts import completed_meeting_summary, reported_meeting_summary


def event(identifier: str, reference: str, village: str) -> dict[str, Any]:
    return {
        "record_id": identifier,
        "english_translation": "A meeting was held.",
        "activity_details": {
            "activity": "Meeting",
            "activity_status": "completed",
            "verified_event_count": 1,
            "named_villages": [{"english": village}],
            "meeting_evidence": {"event_reference": reference},
        },
    }


def test_village_totals_deduplicate_without_climate_requirement() -> None:
    result = completed_meeting_summary(
        [
            event("a", "e1", "Village A"),
            event("b", "e1", "Village A"),
            event("c", "e2", "Village B"),
        ]
    )
    assert result["total"] == 2
    assert result["villages"] == {"Village A": 1, "Village B": 1}


def test_conflicts_and_missing_event_identity_are_unknown() -> None:
    result = completed_meeting_summary(
        [
            event("a", "e1", "Village A"),
            event("b", "e1", "Village B"),
            event("c", "", "Village C"),
        ]
    )
    assert result["total"] == 0
    assert result["unclear_report_ids"] == ["a", "b", "c"]


def test_planned_meeting_excluded() -> None:
    report = event("a", "e1", "Village A")
    report["activity_details"]["activity_status"] = "planned"
    report["english_translation"] = "The meeting is planned."
    assert completed_meeting_summary([report])["planned_report_ids"] == ["a"]


def test_held_preparation_meeting_counts_but_future_announcement_does_not() -> None:
    held = event("held", "", "Village A")
    held["activity_details"]["activity_status"] = "unknown"
    held["english_translation"] = (
        "Venue of the Meeting: Village A\n"
        "Topics Discussed: Preparations for the monthly meeting"
    )
    future = event("future", "", "Village A")
    future["activity_details"]["activity_status"] = "unknown"
    future["english_translation"] = "A monthly meeting will be held next week."
    result = reported_meeting_summary([held, future])
    assert result["total"] == 1
    assert result["villages"] == {"Village A": 1}
    assert result["excluded_report_ids"] == ["future"]
    assert result["unverified_identity"] == 1


def test_reports_with_same_event_reference_count_once() -> None:
    result = reported_meeting_summary(
        [event("one", "shared", "Village A"), event("two", "shared", "Village A")]
    )
    assert result["total"] == 1
