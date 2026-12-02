"""Synthetic export tests; no real beneficiary records or remote services."""

import sqlite3
from datetime import timedelta, timezone
from pathlib import Path

import pytest

from collector.importer import ImportResult, import_export, parse_export

ZONE = timezone(timedelta(minutes=330))
FIRST = "10/11/2026, 09:00 - Test Person: Test meeting\nಕನ್ನಡ 🌱\n"
SECOND = "10/11/2026, 09:10 - Test Person: Planned training\n"


def ingest(tmp_path: Path, text: str, group: str = "test-group") -> ImportResult:
    source = tmp_path / "export.txt"
    source.write_text(text, encoding="utf-8")
    return import_export(
        source,
        tmp_path / "state.sqlite3",
        group_id=group,
        approved_groups={"test-group"},
        day_first=True,
        source_zone=ZONE,
    )


def test_repeat_and_overlap_survive_restart(tmp_path: Path) -> None:
    assert ingest(tmp_path, FIRST).new_messages == 1
    assert ingest(tmp_path, FIRST).repeated_file
    assert ingest(tmp_path, FIRST + SECOND) == ImportResult(1, 1, False)
    with sqlite3.connect(tmp_path / "state.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM messages").fetchone() == (2,)
        assert connection.execute("SELECT COUNT(*) FROM evidence").fetchone() == (3,)
        assert connection.execute("SELECT body FROM messages LIMIT 1").fetchone() == (
            "Test meeting\nಕನ್ನಡ 🌱",
        )
        assert connection.execute(
            "SELECT DISTINCT review_status, upload_status FROM messages"
        ).fetchall() == [("pending", "pending")]


def test_identical_occurrences_not_lost(tmp_path: Path) -> None:
    assert ingest(tmp_path, FIRST + FIRST).new_messages == 2
    assert ingest(tmp_path, FIRST + FIRST + SECOND).new_messages == 1


def test_changed_text_and_older_messages_are_preserved(tmp_path: Path) -> None:
    ingest(tmp_path, SECOND)
    assert (
        ingest(tmp_path, FIRST + SECOND.replace("Planned", "Completed")).new_messages
        == 2
    )


def test_rejected_group_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not approved"):
        ingest(tmp_path, FIRST, "unapproved")
    assert not (tmp_path / "state.sqlite3").exists()


def test_invalid_input_does_not_partially_import(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid timestamp"):
        ingest(tmp_path, FIRST + "99/11/2026, 09:10 - Test: invalid\n")
    assert not (tmp_path / "state.sqlite3").exists()


def test_ios_and_unknown_sender() -> None:
    messages = parse_export(
        "[11/10/26, 12:05:01 AM] Test: Hello\n[11/10/26, 12:06:00 AM] Group notice",
        day_first=False,
        source_zone=ZONE,
    )
    assert messages[0].timestamp == "2026-11-09T18:35:01+00:00"
    assert messages[1].sender is None
    assert messages[1].text == "Group notice"


def test_date_settings_cannot_silently_change(tmp_path: Path) -> None:
    ingest(tmp_path, FIRST)
    with pytest.raises(ValueError, match="different date settings"):
        import_export(
            tmp_path / "export.txt",
            tmp_path / "state.sqlite3",
            group_id="test-group",
            approved_groups={"test-group"},
            day_first=False,
            source_zone=ZONE,
        )
