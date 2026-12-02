"""Opt-in live upload of clearly labelled synthetic data to the configured folder."""

import argparse
import json
import logging
import sqlite3
from datetime import UTC

from collector.drive_auth import PRIVATE
from collector.drive_client import DriveError, GoogleDrive, verify_copy
from collector.importer import import_export
from collector.upload import upload_pending


def main() -> int:
    """Use a separate local database; never read real WhatsApp exports."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--retry-blocked", action="store_true")
    arguments = parser.parse_args()
    logging.disable(logging.CRITICAL)
    root = PRIVATE / "synthetic-upload-check"
    root.mkdir(parents=True, exist_ok=True)
    source = root / "synthetic.txt"
    source.write_text(
        "10/11/2026, 09:00 - Synthetic Test Sender: SYNTHETIC TEST ONLY - not a real activity.\n"
        "Unicode preservation check: ಕನ್ನಡ 🌱\n"
        "10/11/2026, 09:05 - Synthetic Test Sender: SYNTHETIC TEST ONLY - planned demo meeting.\n",
        encoding="utf-8",
    )
    database = root / "state.sqlite3"
    group_id = "synthetic-upload-check"
    drive = None
    try:
        folder_id = json.loads(
            (PRIVATE / "pilot.json").read_text(encoding="utf-8-sig")
        )["drive_folder_id"]
        drive = GoogleDrive(PRIVATE / "google-token.json")
        results = []
        for _ in range(2):
            import_export(
                source,
                database,
                group_id=group_id,
                approved_groups={group_id},
                day_first=True,
                source_zone=UTC,
            )
            result = upload_pending(
                database,
                drive,
                group_id=group_id,
                approved_groups={group_id},
                folder_id=folder_id,
                retry_blocked=arguments.retry_blocked,
            )
            if result.error:
                raise DriveError(result.error)
            if result.remaining_messages:
                raise RuntimeError("Synthetic upload did not complete")
            results.append(result.completed_batches)
        with sqlite3.connect(database) as connection:
            rows = connection.execute(
                "SELECT export_id, drive_id, payload FROM uploads WHERE status='complete'"
            ).fetchall()
        if len(rows) != 1 or results[1] != 0:
            raise RuntimeError("Repeat import unexpectedly produced another batch")
        export_id, file_id, payload = rows[0]
        metadata = drive.lookup(file_id)
        if metadata is None:
            raise RuntimeError("Synthetic file missing")
        verify_copy(metadata, file_id, folder_id, export_id, payload)
        print(
            json.dumps(
                {
                    "status": "verified",
                    "synthetic_messages": 2,
                    "repeat_uploads": 0,
                    "drive_file_id": file_id,
                }
            )
        )
        return 0
    except Exception as error:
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
