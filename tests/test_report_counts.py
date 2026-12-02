"""Supported meeting counts require report evidence, not review database state."""

from impact_framework.counts import meeting_report_ids, supported_meetings


def _report(report_id: str, reference: str) -> dict[str, object]:
    return {
        "record_id": report_id,
        "activity_details": {
            "activity_status": "completed",
            "verified_event_count": 1,
            "meeting_evidence": {
                "event_reference": reference,
                "completion": "Meeting held on 12 September in Demo Village",
                "climate": "Climate adaptation was discussed",
                "capacity": "Community members practised planning actions",
            },
        },
    }


def test_counts_distinct_events_with_complete_evidence() -> None:
    reports = [_report("one", "event-1"), _report("two", "EVENT-1")]
    assert supported_meetings(reports) == [
        (
            "event-1",
            "one",
            "Meeting held on 12 September in Demo Village; "
            "Climate adaptation was discussed; "
            "Community members practised planning actions",
        )
    ]


def test_unknown_or_missing_evidence_does_not_count() -> None:
    incomplete = _report("one", "event-1")
    details = incomplete["activity_details"]
    assert isinstance(details, dict)
    details["verified_event_count"] = None
    assert supported_meetings([incomplete]) == []
    details["verified_event_count"] = 1
    evidence = details["meeting_evidence"]
    assert isinstance(evidence, dict)
    evidence["capacity"] = ""
    assert supported_meetings([incomplete]) == []


def test_meeting_reports_include_plans_without_claiming_completed_events() -> None:
    reports = [
        {
            "record_id": "one",
            "english_translation": "A meeting was held; the next meeting was planned.",
            "activity_details": {"verified_event_count": None},
        },
        {
            "record_id": "two",
            "english_translation": "Monthly meeting preparations were discussed.",
            "activity_details": {"verified_event_count": None},
        },
        {
            "record_id": "three",
            "english_translation": "Training was planned.",
            "activity_details": {"verified_event_count": None},
        },
    ]
    assert meeting_report_ids(reports) == ["one", "two"]
    assert supported_meetings(reports) == []
