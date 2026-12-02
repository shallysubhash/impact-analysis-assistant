"""Bounded Drive HTTP operations; private provider responses never enter errors."""

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any

from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from requests.exceptions import RequestException

from collector.drive_auth import DRIVE_SCOPE, save_token

API = "https://www.googleapis.com/drive/v3/files"
FIELDS = "id,parents,md5Checksum,size,trashed,mimeType,appProperties,capabilities(canAddChildren)"


class DriveError(Exception):
    """Safe category plus retry policy, never a raw HTTP response."""

    def __init__(self, category: str, retryable: bool = False) -> None:
        super().__init__(category)
        self.category = category
        self.retryable = retryable


def validate_id(value: str) -> str:
    """Reject path/query injection in externally supplied Drive IDs."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid Drive identifier")
    return value


def verify_copy(
    metadata: dict[str, Any],
    file_id: str,
    folder_id: str,
    export_id: str,
    payload: bytes,
) -> None:
    """Require identity, location and content checksum before acknowledging."""
    if (
        metadata.get("id") != file_id
        or folder_id not in metadata.get("parents", [])
        or metadata.get("trashed") is not False
        or metadata.get("mimeType") != "application/json"
        or str(metadata.get("size")) != str(len(payload))
        or metadata.get("md5Checksum")
        != hashlib.md5(payload, usedforsecurity=False).hexdigest()
        or metadata.get("appProperties", {}).get("export_id") != export_id
    ):
        raise DriveError("remote_copy_mismatch")


class GoogleDrive:
    """Drive client using the existing per-file OAuth grant."""

    def __init__(self, token_path: Path) -> None:
        self.token_path = token_path
        # Google's library exposes these methods without complete type annotations.
        self.credentials = Credentials.from_authorized_user_file(  # type: ignore[no-untyped-call]
            str(token_path), [DRIVE_SCOPE]
        )
        self.session = AuthorizedSession(self.credentials, refresh_timeout=30)  # type: ignore[no-untyped-call]

    def close(self) -> None:
        """Release HTTP connections."""
        self.session.close()  # type: ignore[no-untyped-call]

    def _request(
        self,
        method: str,
        url: str,
        *,
        data: bytes | None = None,
        content_type: str | None = None,
        missing_ok: bool = False,
    ) -> dict[str, Any] | None:
        try:
            response = self.session.request(  # type: ignore[no-untyped-call]
                method,
                url,
                data=data,
                headers={"Content-Type": content_type} if content_type else {},
                timeout=30,
                max_allowed_time=60,
                allow_redirects=False,
            )
        except RefreshError as error:
            raise DriveError(
                "sign_in_required", bool(getattr(error, "retryable", False))
            ) from None
        except (RequestException, TransportError, TimeoutError):
            raise DriveError("network_error", True) from None
        # Persist refreshed credentials without exposing them to logs.
        save_token(self.token_path, self.credentials.to_json())
        if response.status_code == 404 and missing_ok:
            return None
        if not 200 <= response.status_code < 300:
            status = response.status_code
            reason = ""
            try:
                reason = (
                    response.json()
                    .get("error", {})
                    .get("errors", [{}])[0]
                    .get("reason", "")
                )
            except (ValueError, AttributeError, IndexError, TypeError):
                pass
            if (
                status in (408, 409, 429)
                or status >= 500
                or reason
                in (
                    "rateLimitExceeded",
                    "userRateLimitExceeded",
                )
            ):
                raise DriveError("temporary_drive_error", True)
            if status == 401:
                raise DriveError("sign_in_required")
            if status == 403:
                if reason == "storageQuotaExceeded":
                    raise DriveError("storage_quota_exceeded")
                raise DriveError("permission_or_quota_denied")
            if status == 404:
                raise DriveError("destination_missing")
            raise DriveError("drive_request_rejected")
        try:
            result = response.json()
        except ValueError:
            raise DriveError("invalid_drive_response", True) from None
        if not isinstance(result, dict):
            raise DriveError("invalid_drive_response", True)
        return result

    def check_folder(self, folder_id: str) -> None:
        """Verify destination is available and writable before sending content."""
        folder = self._request(
            "GET",
            f"{API}/{validate_id(folder_id)}?fields={FIELDS}&supportsAllDrives=true",
        )
        if (
            not folder
            or folder.get("mimeType") != "application/vnd.google-apps.folder"
            or folder.get("trashed") is not False
            or folder.get("capabilities", {}).get("canAddChildren") is not True
        ):
            raise DriveError("destination_not_writable")

    def reserve_id(self) -> str:
        """Allocate an ID to persist before creating a remote file."""
        result = self._request(
            "GET", f"{API}/generateIds?count=1&space=drive&type=files"
        )
        ids = result.get("ids") if result else None
        if not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str):
            raise DriveError("invalid_drive_response", True)
        return validate_id(ids[0])

    def lookup(self, file_id: str) -> dict[str, Any] | None:
        """Find the same allocated ID on every recovery attempt."""
        return self._request(
            "GET",
            f"{API}/{validate_id(file_id)}?fields={FIELDS}&supportsAllDrives=true",
            missing_ok=True,
        )

    def create(
        self, file_id: str, folder_id: str, export_id: str, payload: bytes
    ) -> None:
        """Create small immutable JSON content using a previously persisted ID."""
        metadata = json.dumps(
            {
                "id": validate_id(file_id),
                "parents": [validate_id(folder_id)],
                "name": f"whatsapp-messages-{export_id}.json",
                "mimeType": "application/json",
                "appProperties": {"export_id": export_id},
            }
        ).encode()
        boundary = "impact_" + uuid.uuid4().hex
        content = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
            + metadata
            + f"\r\n--{boundary}\r\nContent-Type: application/json\r\n\r\n".encode()
            + payload
            + f"\r\n--{boundary}--\r\n".encode()
        )
        result = self._request(
            "POST",
            "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id&supportsAllDrives=true",
            data=content,
            content_type=f"multipart/related; boundary={boundary}",
        )
        if not result or result.get("id") != file_id:
            raise DriveError("invalid_drive_response", True)
