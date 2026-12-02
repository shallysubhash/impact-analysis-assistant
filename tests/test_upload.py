"""Upload reliability tests with synthetic content and an in-memory Drive."""

import hashlib
import json
import sqlite3
from datetime import UTC
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from collector.drive_client import DriveError, GoogleDrive
from collector.importer import import_export
from collector.upload import upload_lock, upload_pending


class SimulatedCrash(BaseException):
    """Represent process death after remote acceptance."""


class FakeDrive:
    def __init__(self) -> None:
        self.files: dict[str, dict[str, Any]] = {}
        self.payloads: list[bytes] = []
        self.creates = 0
        self.reservations = 0
        self.failures = 0
        self.permission_denied = False
        self.crash = False
        self.lose_response = False

    def check_folder(self, folder_id: str) -> None:
        if self.permission_denied:
            raise DriveError("permission_or_quota_denied")
        if self.failures:
            self.failures -= 1
            raise DriveError("network_error", True)

    def reserve_id(self) -> str:
        self.reservations += 1
        return f"remote-{self.reservations}"

    def lookup(self, file_id: str) -> dict[str, Any] | None:
        return self.files.get(file_id)

    def create(
        self, file_id: str, folder_id: str, export_id: str, payload: bytes
    ) -> None:
        assert file_id not in self.files
        self.creates += 1
        self.payloads.append(payload)
        self.files[file_id] = {
            "id": file_id,
            "parents": [folder_id],
            "trashed": False,
            "size": str(len(payload)),
            "mimeType": "application/json",
            "md5Checksum": hashlib.md5(payload, usedforsecurity=False).hexdigest(),
            "appProperties": {"export_id": export_id},
        }
        if self.crash:
            self.crash = False
            raise SimulatedCrash()
        if self.lose_response:
            self.lose_response = False
            raise DriveError("network_error", True)


def ingest(tmp_path: Path, count: int = 1, group: str = "approved") -> Path:
    source = tmp_path / "synthetic.txt"
    source.write_text(
        "".join(
            f"10/11/2026, 09:00 - Synthetic Sender: Test {i} ಕನ್ನಡ 🌱\n"
            for i in range(count)
        ),
        encoding="utf-8",
    )
    database = tmp_path / "state.sqlite3"
    import_export(
        source,
        database,
        group_id=group,
        approved_groups={group},
        day_first=True,
        source_zone=UTC,
    )
    return database


def run(database: Path, drive: FakeDrive, *, retry_blocked: bool = False) -> None:
    upload_pending(
        database,
        drive,
        group_id="approved",
        approved_groups={"approved"},
        folder_id="folder",
        retry_blocked=retry_blocked,
        sleep=lambda _: None,
    )


def test_only_new_messages_uploaded_and_review_unchanged(tmp_path: Path) -> None:
    database = ingest(tmp_path)
    drive = FakeDrive()
    run(database, drive)
    run(database, drive)
    ingest(tmp_path, 2)
    run(database, drive)
    assert drive.creates == 2
    assert [len(json.loads(payload)["messages"]) for payload in drive.payloads] == [
        1,
        1,
    ]
    record = json.loads(drive.payloads[0])["messages"][0]
    assert record["text"] == "Test 0 ಕನ್ನಡ 🌱"
    assert record["evidence"][0]["import_digest"]
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT DISTINCT upload_status, review_status FROM messages"
        ).fetchall() == [("uploaded", "pending")]


@pytest.mark.parametrize("crash", [False, True])
def test_remote_success_before_local_ack_does_not_duplicate(
    tmp_path: Path, crash: bool
) -> None:
    database = ingest(tmp_path)
    drive = FakeDrive()
    drive.crash = crash
    drive.lose_response = not crash
    if crash:
        with pytest.raises(SimulatedCrash):
            run(database, drive)
    run(database, drive)
    assert drive.creates == 1
    assert drive.reservations == 1
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT status FROM uploads").fetchone() == (
            "complete",
        )


def test_outage_preserves_backlog_and_bounds_retries(tmp_path: Path) -> None:
    database = ingest(tmp_path)
    drive = FakeDrive()
    drive.failures = 3
    run(database, drive)
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT status, attempts, error FROM uploads"
        ).fetchone() == ("retry", 3, "network_error")
        assert connection.execute("SELECT upload_status FROM messages").fetchone() == (
            "queued",
        )
    run(database, drive)
    assert drive.creates == 1


def test_permission_failure_needs_explicit_retry(tmp_path: Path) -> None:
    database = ingest(tmp_path)
    drive = FakeDrive()
    drive.permission_denied = True
    run(database, drive)
    drive.permission_denied = False
    run(database, drive)
    assert drive.creates == 0
    run(database, drive, retry_blocked=True)
    assert drive.creates == 1


def test_wrong_remote_content_is_not_acknowledged(tmp_path: Path) -> None:
    database = ingest(tmp_path)
    drive = FakeDrive()
    drive.crash = True
    with pytest.raises(SimulatedCrash):
        run(database, drive)
    drive.files["remote-1"]["md5Checksum"] = "wrong"
    run(database, drive)
    assert drive.creates == 1
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT status, error FROM uploads").fetchone() == (
            "blocked",
            "remote_copy_mismatch",
        )


def test_concurrent_worker_is_excluded(tmp_path: Path) -> None:
    database = ingest(tmp_path)
    drive = FakeDrive()
    with upload_lock(database):
        with pytest.raises(DriveError, match="uploader_busy"):
            run(database, drive)
    assert drive.creates == 0
    run(database, drive)
    assert drive.creates == 1


def test_batches_and_group_isolation(tmp_path: Path) -> None:
    database = ingest(tmp_path, 101)
    ingest(tmp_path, 1, "other-group")
    drive = FakeDrive()
    run(database, drive)
    assert [len(json.loads(payload)["messages"]) for payload in drive.payloads] == [
        100,
        1,
    ]
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT upload_status FROM messages WHERE group_id='other-group'"
        ).fetchone() == ("pending",)
    with pytest.raises(ValueError, match="not approved"):
        upload_pending(
            database,
            drive,
            group_id="other-group",
            approved_groups={"approved"},
            folder_id="folder",
        )


def test_destination_cannot_silently_change(tmp_path: Path) -> None:
    database = ingest(tmp_path)
    drive = FakeDrive()
    run(database, drive)
    with pytest.raises(ValueError, match="Destination changed"):
        upload_pending(
            database,
            drive,
            group_id="approved",
            approved_groups={"approved"},
            folder_id="different",
        )
    assert drive.creates == 1


def test_storage_quota_error_is_actionable(tmp_path: Path) -> None:
    with (
        patch("collector.drive_client.Credentials"),
        patch("collector.drive_client.AuthorizedSession") as session,
        patch("collector.drive_client.save_token"),
    ):
        session.return_value.request.return_value.status_code = 403
        session.return_value.request.return_value.json.return_value = {
            "error": {"errors": [{"reason": "storageQuotaExceeded"}]}
        }
        drive = GoogleDrive(tmp_path / "fake.json")
        with pytest.raises(DriveError, match="storage_quota_exceeded") as caught:
            drive.check_folder("folder")
        assert not caught.value.retryable


def test_batch_limit_reports_unbatched_messages(tmp_path: Path) -> None:
    database = ingest(tmp_path, 101)
    drive = FakeDrive()
    result = upload_pending(
        database,
        drive,
        group_id="approved",
        approved_groups={"approved"},
        folder_id="folder",
        max_batches=1,
    )
    assert result.completed_batches == 1
    assert result.remaining_messages == 1


@pytest.mark.parametrize(
    ("status", "category", "retryable"),
    [
        (401, "sign_in_required", False),
        (403, "permission_or_quota_denied", False),
        (429, "temporary_drive_error", True),
        (503, "temporary_drive_error", True),
    ],
)
def test_http_errors_are_safe_and_classified(
    tmp_path: Path, status: int, category: str, retryable: bool
) -> None:
    with (
        patch("collector.drive_client.Credentials"),
        patch("collector.drive_client.AuthorizedSession") as session,
        patch("collector.drive_client.save_token"),
    ):
        session.return_value.request.return_value.status_code = status
        session.return_value.request.return_value.json.return_value = {
            "error": {"message": "PRIVATE MESSAGE SECRET", "errors": []}
        }
        drive = GoogleDrive(tmp_path / "fake.json")
        with pytest.raises(DriveError) as caught:
            drive.check_folder("folder")
        assert str(caught.value) == category
        assert caught.value.retryable is retryable
        assert session.return_value.request.call_args.kwargs["allow_redirects"] is False
        assert session.return_value.request.call_args.kwargs["timeout"] == 30
