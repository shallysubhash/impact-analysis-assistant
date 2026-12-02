"""Synthetic checks for labelled place extraction."""

import json
from pathlib import Path

from impact_framework.search import ReportQuery, search_reports
from impact_framework.translated_reports import load_translated_reports


def test_place_lists_and_unknown_fields(tmp_path: Path) -> None:
    (tmp_path / "sample.json").write_text(
        json.dumps(
            {
                "record_type": "unreviewed_translation",
                "translation_id": "synthetic",
                "original_text": "ಕೃತಕ ವರದಿ",
                "english_text": "Gram Panchayat: Demo North, Demo South\nVillage Name: All villages, especially a meeting\nTopic: Monthly meeting",
            }
        ),
        encoding="utf-8",
    )
    reports = load_translated_reports(tmp_path)
    assert len(search_reports(reports, ReportQuery(place="Demo South"))) == 1
    assert search_reports(reports, ReportQuery(place="Other Village")) == []
    assert reports[0]["activity_details"]["named_villages"] == []
    assert reports[0]["activity_details"]["participants"] is None
    assert reports[0]["activity_details"]["verified_event_count"] is None
    assert reports[0]["synthetic"] is False
