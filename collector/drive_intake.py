"""Explicit, local intake of operator-approved Drive text exports."""

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from google.auth.exceptions import RefreshError, TransportError
from requests.exceptions import RequestException

from collector.drive_auth import save_token
from collector.drive_client import API, DriveError, GoogleDrive, validate_id
from collector.importer import MAX_BYTES, import_export


class IntakeDrive(GoogleDrive):
    """Read only files visible under the existing per-file OAuth grant."""

    def text_files(self, folder: str) -> list[dict[str, Any]]:
        folder = validate_id(folder)
        metadata = self._request("GET", f"{API}/{folder}?fields=mimeType,trashed")
        if (
            not metadata
            or metadata.get("trashed")
            or metadata.get("mimeType") != "application/vnd.google-apps.folder"
        ):
            raise DriveError("input_folder_unavailable")
        files: list[dict[str, Any]] = []
        token = ""
        for _ in range(10):
            params = {
                "q": f"'{folder}' in parents and trashed=false",
                "pageSize": "100",
                "fields": "nextPageToken,files(id,name,size,md5Checksum,version,mimeType)",
                "pageToken": token,
            }
            page = self._request("GET", API + "?" + urlencode(params))
            if not page or not isinstance(page.get("files"), list):
                raise DriveError("invalid_drive_response")
            files.extend(
                row
                for row in page["files"]
                if isinstance(row, dict)
                and str(row.get("name", "")).lower().endswith(".txt")
                and row.get("mimeType") == "text/plain"
            )
            token = page.get("nextPageToken", "")
            if not token:
                return files
        raise DriveError("folder_too_large")

    def download(self, file_id: str) -> bytes:
        try:
            with self.session.request(  # type: ignore[no-untyped-call]
                "GET",
                f"{API}/{validate_id(file_id)}?alt=media",
                stream=True,
                timeout=30,
                max_allowed_time=60,
                allow_redirects=False,
            ) as response:
                save_token(self.token_path, self.credentials.to_json())
                if response.status_code == 401:
                    raise DriveError("sign_in_required")
                if response.status_code != 200:
                    raise DriveError("download_denied_or_unavailable")
                content = bytearray()
                for chunk in response.iter_content(65536):
                    content.extend(chunk)
                    if len(content) > MAX_BYTES:
                        raise DriveError("file_too_large")
                return bytes(content)
        except RefreshError:
            raise DriveError("sign_in_required") from None
        except (RequestException, TransportError, TimeoutError):
            raise DriveError("network_error", True) from None


@dataclass
class IntakeResult:
    processed: int = 0
    skipped: int = 0
    new_messages: int = 0
    overlapping_messages: int = 0


def receive_exports(
    private: Path, drive: IntakeDrive, folder: str, group: str
) -> IntakeResult:
    """Download verified bytes and import; acknowledge only successful imports."""
    inbox = private / "drive_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    result = IntakeResult()
    with (
        closing(sqlite3.connect(inbox / "intake.sqlite3", timeout=1)) as ledger,
        ledger,
    ):
        ledger.execute(
            "CREATE TABLE IF NOT EXISTS received (folder TEXT, source TEXT, file TEXT, version TEXT, PRIMARY KEY(folder,source,file,version))"
        )
        ledger.execute("BEGIN IMMEDIATE")
        for row in drive.text_files(folder):
            file_id = validate_id(row["id"])
            version = str(row.get("version", ""))
            if not version or not row.get("md5Checksum"):
                raise DriveError("file_metadata_incomplete")
            key = (folder, group, file_id, version)
            if ledger.execute(
                "SELECT 1 FROM received WHERE folder=? AND source=? AND file=? AND version=?",
                key,
            ).fetchone():
                result.skipped += 1
                continue
            if int(row.get("size", MAX_BYTES + 1)) > MAX_BYTES:
                raise DriveError("file_too_large")
            raw = drive.download(file_id)
            if (
                len(raw) != int(row["size"])
                or hashlib.md5(raw, usedforsecurity=False).hexdigest()
                != row["md5Checksum"]
            ):
                raise DriveError("download_checksum_mismatch")
            name = hashlib.sha256((file_id + ":" + version).encode()).hexdigest()
            destination = inbox / f"{name}.txt"
            temporary = inbox / f"{uuid.uuid4().hex}.part"
            try:
                temporary.write_bytes(raw)
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
            imported = import_export(
                destination,
                private / "state.sqlite3",
                group_id=group,
                approved_groups={group},
                day_first=False,
                source_zone=timezone(timedelta(minutes=330)),
            )
            ledger.execute("INSERT INTO received VALUES (?, ?, ?, ?)", key)
            result.processed += 1
            result.new_messages += imported.new_messages
            result.overlapping_messages += imported.overlapping_messages
    return result


def check_drive(private: Path) -> IntakeResult:
    """Use existing folder configuration and token, without widening permissions."""
    pilot = json.loads((private / "pilot.json").read_text(encoding="utf-8-sig"))
    folder = validate_id(pilot["drive_folder_id"])
    drive = IntakeDrive(private / "google-token.json")
    try:
        return receive_exports(private, drive, folder, "koratagere-tumkur-export")
    finally:
        drive.close()
