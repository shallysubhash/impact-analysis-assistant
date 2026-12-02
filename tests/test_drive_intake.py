"""Synthetic Drive intake checks; no network or private exports."""

import hashlib
from pathlib import Path
from unittest.mock import Mock

import pytest

from collector.drive_client import DriveError
from collector.drive_intake import IntakeDrive, receive_exports


def test_intake_repeat_and_changed_version(tmp_path: Path) -> None:
    raw = b"11/12/2026, 10:00 - Demo: Synthetic meeting\n"
    drive = Mock(spec=IntakeDrive)
    row = {
        "id": "safe-id",
        "version": "1",
        "size": str(len(raw)),
        "md5Checksum": hashlib.md5(raw, usedforsecurity=False).hexdigest(),
    }
    drive.text_files.return_value = [row]
    drive.download.return_value = raw
    first = receive_exports(tmp_path, drive, "folder", "synthetic-source")
    assert first.new_messages == 1
    assert receive_exports(tmp_path, drive, "folder", "synthetic-source").skipped == 1
    assert drive.download.call_count == 1
    row["version"] = "2"
    again = receive_exports(tmp_path, drive, "folder", "synthetic-source")
    assert again.new_messages == 0
    assert again.overlapping_messages == 1


def test_bad_download_remains_retryable(tmp_path: Path) -> None:
    raw = b"11/12/2026, 10:00 - Demo: Synthetic meeting\n"
    drive = Mock(spec=IntakeDrive)
    drive.text_files.return_value = [
        {
            "id": "safe-id",
            "version": "1",
            "size": str(len(raw)),
            "md5Checksum": hashlib.md5(raw, usedforsecurity=False).hexdigest(),
        }
    ]
    drive.download.return_value = b"incomplete"
    with pytest.raises(DriveError, match="checksum"):
        receive_exports(tmp_path, drive, "folder", "synthetic-source")
    assert not (tmp_path / "state.sqlite3").exists()
    drive.download.return_value = raw
    assert (
        receive_exports(tmp_path, drive, "folder", "synthetic-source").new_messages == 1
    )
