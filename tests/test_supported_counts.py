from pathlib import Path

from impact_framework.review_store import save_review, supported_meetings


def test_supported_meetings_latest_review_and_duplicates(tmp_path: Path) -> None:
    database = tmp_path / "reviews.sqlite3"
    save_review(database, "a", "KA-P04-R06", "approved", "reviewed", "Staff")
    assert supported_meetings(database) == []
    for report in ("a", "b"):
        save_review(
            database,
            report,
            "KA-P04-R06",
            "approved",
            "reviewed",
            "Staff",
            "event-1",
            "Synthetic completed climate meeting evidence",
        )
    assert len(supported_meetings(database)) == 1
    save_review(database, "a", "KA-P04-R06", "rejected", "duplicate", "Staff")
    assert len(supported_meetings(database)) == 1
    save_review(
        database, "b", "KA-P04-R06", "needs_clarification", "check evidence", "Staff"
    )
    assert supported_meetings(database) == []
