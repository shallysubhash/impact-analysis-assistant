"""Upload durable message batches with bounded retries and crash reconciliation."""

import argparse
import json
import logging
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from collector.drive_auth import PRIVATE
from collector.drive_client import DriveError, GoogleDrive, validate_id, verify_copy
from collector.exports import (
    acknowledge,
    initialise,
    prepare_batch,
    prepare_translation_batch,
)


class Drive(Protocol):
    """Network boundary replaced by a fake in offline tests."""

    def check_folder(self, folder_id: str) -> None: ...
    def reserve_id(self) -> str: ...
    def lookup(self, file_id: str) -> dict[str, Any] | None: ...
    def create(
        self, file_id: str, folder_id: str, export_id: str, payload: bytes
    ) -> None: ...


@dataclass
class UploadResult:
    """Safe operational counts; a pending batch is never reported as uploaded."""

    completed_batches: int = 0
    remaining_batches: int = 0
    remaining_messages: int = 0
    error: str | None = None


@contextmanager
def upload_lock(database: Path) -> Iterator[None]:
    """Exclude concurrent workers; the OS releases SQLite locks after a crash."""
    lock = sqlite3.connect(database.with_suffix(".upload-lock.sqlite3"), timeout=0.1)
    try:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            raise DriveError("uploader_busy") from None
        yield
    finally:
        lock.rollback()
        lock.close()


def send_batch(
    connection: sqlite3.Connection,
    drive: Drive,
    export_id: str,
    *,
    sleep: Callable[[float], None],
) -> str | None:
    """Use three attempts per run; preserve IDs and content across all failures."""
    for attempt in range(3):
        row = connection.execute(
            "SELECT folder_id, payload, drive_id FROM uploads WHERE export_id=?",
            (export_id,),
        ).fetchone()
        folder_id, payload, file_id = row
        with connection:
            connection.execute(
                "UPDATE uploads SET attempts=attempts+1 WHERE export_id=?", (export_id,)
            )
        try:
            drive.check_folder(folder_id)
            if file_id is None:
                file_id = drive.reserve_id()
                with connection:
                    connection.execute(
                        "UPDATE uploads SET drive_id=? WHERE export_id=?",
                        (file_id, export_id),
                    )
            metadata = drive.lookup(file_id)
            if metadata is None:
                drive.create(file_id, folder_id, export_id, payload)
                metadata = drive.lookup(file_id)
            if metadata is None:
                raise DriveError("remote_copy_not_visible", True)
            verify_copy(metadata, file_id, folder_id, export_id, payload)
            acknowledge(connection, export_id)
            return None
        except DriveError as error:
            with connection:
                connection.execute(
                    "UPDATE uploads SET status=?, error=? WHERE export_id=?",
                    (
                        "retry" if error.retryable else "blocked",
                        error.category,
                        export_id,
                    ),
                )
            if not error.retryable or attempt == 2:
                return error.category
            sleep(2**attempt)
    raise AssertionError("Unreachable retry state")


def upload_pending(
    database: Path,
    drive: Drive,
    *,
    group_id: str,
    approved_groups: set[str],
    folder_id: str,
    max_batches: int = 10,
    retry_blocked: bool = False,
    sleep: Callable[[float], None] = time.sleep,
    kind: str = "messages",
) -> UploadResult:
    """Send only the explicit approved group's new records to a pinned destination."""
    if not group_id or group_id not in approved_groups:
        raise ValueError("Group is not approved")
    validate_id(folder_id)
    if kind not in ("messages", "translations"):
        raise ValueError("Unknown export kind")
    if not 1 <= max_batches <= 100:
        raise ValueError("Batch limit must be between 1 and 100")
    if not database.is_file():
        raise FileNotFoundError("Import a file before uploading")
    result = UploadResult()
    with upload_lock(database):
        connection = sqlite3.connect(database, timeout=10)
        try:
            initialise(connection)
            if kind == "translations":
                from collector.translation import initialise_translations

                initialise_translations(connection)
            previous = connection.execute(
                "SELECT DISTINCT folder_id FROM uploads WHERE group_id=?",
                (group_id,),
            ).fetchall()
            if any(row[0] != folder_id for row in previous):
                raise ValueError("Destination changed; explicit migration required")
            if retry_blocked:
                with connection:
                    connection.execute(
                        "UPDATE uploads SET status='retry' WHERE group_id=? AND kind=? AND status='blocked'",
                        (group_id, kind),
                    )
            for _ in range(max_batches):
                pending = connection.execute(
                    "SELECT export_id, status, error FROM uploads WHERE group_id=? "
                    "AND kind=? AND status!='complete' ORDER BY rowid LIMIT 1",
                    (group_id, kind),
                ).fetchone()
                if pending and pending[1] == "blocked":
                    result.error = pending[2]
                    break
                export_id = (
                    pending[0]
                    if pending
                    else (
                        prepare_translation_batch
                        if kind == "translations"
                        else prepare_batch
                    )(connection, group_id, folder_id)
                )
                if export_id is None:
                    break
                result.error = send_batch(connection, drive, export_id, sleep=sleep)
                if result.error:
                    break
                result.completed_batches += 1
            result.remaining_batches = connection.execute(
                "SELECT COUNT(*) FROM uploads WHERE group_id=? AND kind=? AND status!='complete'",
                (group_id, kind),
            ).fetchone()[0]
            result.remaining_messages = connection.execute(
                (
                    "SELECT COUNT(*) FROM translations WHERE group_id=? AND status='completed' AND upload_status!='uploaded'"
                    if kind == "translations"
                    else "SELECT COUNT(*) FROM messages WHERE group_id=? AND upload_status!='uploaded'"
                ),
                (group_id,),
            ).fetchone()[0]
            return result
        finally:
            connection.close()


def main() -> int:
    """Upload explicitly requested records; log only safe operational outcomes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=PRIVATE / "state.sqlite3")
    parser.add_argument("--group-id", required=True)
    parser.add_argument("--approved-group", action="append", required=True)
    parser.add_argument("--max-batches", type=int, default=10)
    parser.add_argument("--retry-blocked", action="store_true")
    parser.add_argument(
        "--kind", choices=["messages", "translations"], default="messages"
    )
    arguments = parser.parse_args()
    logging.disable(logging.CRITICAL)
    drive = None
    try:
        pilot = json.loads((PRIVATE / "pilot.json").read_text(encoding="utf-8-sig"))
        folder_id = pilot["drive_folder_id"]
        if not isinstance(folder_id, str):
            raise ValueError("Missing destination")
        drive = GoogleDrive(PRIVATE / "google-token.json")
        result = upload_pending(
            arguments.database,
            drive,
            group_id=arguments.group_id,
            approved_groups=set(arguments.approved_group),
            folder_id=folder_id,
            max_batches=arguments.max_batches,
            retry_blocked=arguments.retry_blocked,
            kind=arguments.kind,
        )
        print(json.dumps(asdict(result)))
        return 1 if result.error else 0
    except Exception as error:
        # Worker boundary: private paths, payloads and provider errors stay out of logs.
        category = (
            error.category if isinstance(error, DriveError) else type(error).__name__
        )
        print(json.dumps({"status": "failed", "category": category}))
        return 1
    finally:
        if drive is not None:
            drive.close()


if __name__ == "__main__":
    raise SystemExit(main())
