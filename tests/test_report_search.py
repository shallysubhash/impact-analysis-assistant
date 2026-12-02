"""Local search tests use synthetic reports only."""

from typing import Any

import pytest

from impact_framework.search import ReportQuery, parse_period, search_reports


@pytest.fixture
def reports() -> list[dict[str, Any]]:
    return [
        {
            "id": "synthetic-1",
            "original_text": "ಮಾಸಿಕ ಸಭೆ",
            "english_translation": "Monthly meeting preparations",
            "activity_details": {
                "gram_panchayats": [{"original": "ವಡ್ಡಗೆರೆ", "english": "Vaddagere"}],
                "named_villages": [{"original": "ಬಿದಲೋಟ್ಟಿ", "english": "Bidalotti"}],
                "topics": ["Monthly meeting preparations"],
                "reporting_period": {
                    "start_month": 9,
                    "start_day": 12,
                    "end_month": 9,
                    "end_day": 19,
                    "year": None,
                },
            },
        },
        {
            "id": "synthetic-2",
            "original_text": "ಮಾಸಿಕ ಸಭೆ",
            "english_translation": "Monthly meeting preparations",
            "activity_details": {
                "gram_panchayats": [
                    {"original": "ಅಕ್ಕಿರಾಂಪುರ", "english": "Akkirampura"}
                ],
                "named_villages": [],
                "topics": ["Monthly meeting preparations"],
                "reporting_period": {
                    "start_month": 9,
                    "start_day": 12,
                    "end_month": 9,
                    "end_day": 19,
                    "year": None,
                },
            },
        },
        {
            "id": "synthetic-3",
            "english_translation": "Area-wide discussions",
            "activity_details": {
                "gram_panchayats": None,
                "named_villages": None,
                "topics": ["Livelihood"],
                "reporting_period": {
                    "start_month": 9,
                    "start_day": 12,
                    "end_month": 9,
                    "end_day": 19,
                    "year": None,
                },
            },
        },
    ]


def test_searches_english_and_kannada_places(reports: list[dict[str, Any]]) -> None:
    assert [
        r["id"] for r in search_reports(reports, ReportQuery(place="vaddagere"))
    ] == ["synthetic-1"]
    assert [r["id"] for r in search_reports(reports, ReportQuery(place="ವಡ್ಡಗೆರೆ"))] == [
        "synthetic-1"
    ]
    assert [
        r["id"] for r in search_reports(reports, ReportQuery(place="Akkirampura"))
    ] == ["synthetic-2"]


def test_topic_and_yearless_period_search(reports: list[dict[str, Any]]) -> None:
    query = ReportQuery(
        topic="MONTHLY MEETING", period_start=(9, 15), period_end=(9, 16)
    )
    assert [r["id"] for r in search_reports(reports, query)] == [
        "synthetic-1",
        "synthetic-2",
    ]
    assert parse_period("09-12") == (9, 12)


def test_aggregate_reports_do_not_match_unnamed_places(
    reports: list[dict[str, Any]],
) -> None:
    assert (
        search_reports(reports, ReportQuery(place="Vaddagere"))[0]["id"]
        == "synthetic-1"
    )
    assert all(
        r["id"] != "synthetic-3"
        for r in search_reports(reports, ReportQuery(place="Vaddagere"))
    )


def test_partial_or_invalid_period_rejected() -> None:
    with pytest.raises(ValueError):
        search_reports([], ReportQuery(period_start=(9, 1)))
    with pytest.raises(ValueError):
        parse_period("2026-09-12")
