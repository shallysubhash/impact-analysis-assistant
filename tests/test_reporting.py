"""Synthetic PDF report evidence and missing-data checks."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from impact_framework.reporting import (
    build_report_summary,
    indicator_display,
    render_report_pdf,
)


def test_summary_keeps_report_mentions_separate_from_supported_counts() -> None:
    reports = [
        {
            "record_id": "DEMO-1",
            "english_translation": "A meeting was held in the village.",
            "activity_details": {
                "gram_panchayats": [{"english": "Demo GP"}],
                "named_villages": [{"english": "Demo Village"}],
                "activity": "Community meeting",
                "activity_status": "reported_as_held",
                "verified_event_count": None,
                "topics": ["Monthly meeting"],
                "decisions": [],
                "planned_actions": [],
            },
        }
    ]
    summary = build_report_summary(
        reports,
        "Synthetic demo reports",
        datetime(2026, 11, 26, tzinfo=ZoneInfo("Asia/Kolkata")),
    )
    assert summary["report_count"] == 1
    assert summary["meeting_report_ids"] == ["DEMO-1"]
    assert summary["supported_meetings"] == []
    assert summary["gram_panchayats"] == [{"name": "Demo GP", "report_ids": ["DEMO-1"]}]
    meeting_row = next(
        row for row in summary["indicators"] if row["id"] == "KA-P04-R06"
    )
    assert meeting_row["report_ids"] == ["DEMO-1"]
    display = indicator_display(summary, meeting_row)
    assert "Meetings reported as held: 1" in display
    assert "Demo Village | Community meeting" not in display
    assert "duplicates may affect the total" in display
    assert len(summary["indicators"]) == 10
    assert render_report_pdf(summary).startswith(b"%PDF-")


def test_report_requires_records_and_timezone() -> None:
    with pytest.raises(ValueError, match="no reports"):
        build_report_summary([], "Synthetic")
    with pytest.raises(ValueError, match="timezone"):
        build_report_summary(
            [{"record_id": "DEMO-1"}], "Synthetic", datetime(2026, 1, 1)
        )
