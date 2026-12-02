"""Interactive, least-privilege Google sign-in for the local pilot."""

import argparse
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore[import-untyped]

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
PRIVATE = Path(__file__).resolve().parents[1] / "private"


def save_token(destination: Path, token_json: str) -> None:
    """Atomically retain credentials without printing their values."""
    token = json.loads(token_json)
    if not isinstance(token, dict) or not token.get("refresh_token"):
        raise ValueError("Offline authorisation was not granted")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=destination.parent, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(token_json)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        Path(temporary).unlink(missing_ok=True)


def verify_folder(folder_id: str, access_token: str) -> None:
    """Confirm the configured destination is an accessible, writable Drive folder."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", folder_id):
        raise ValueError("Invalid folder identifier")
    request = Request(
        f"https://www.googleapis.com/drive/v3/files/{folder_id}"
        "?fields=id,mimeType,trashed,capabilities(canAddChildren)&supportsAllDrives=true",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    with urlopen(request, timeout=30) as response:
        folder = json.load(response)
    if (
        folder.get("id") != folder_id
        or folder.get("mimeType") != "application/vnd.google-apps.folder"
        or folder.get("trashed") is not False
        or folder.get("capabilities", {}).get("canAddChildren") is not True
    ):
        raise ValueError("Destination is not an available writable folder")


def connect(
    client_path: Path,
    token_path: Path,
    folder_id: str | None = None,
    *,
    scopes: tuple[str, ...] = (DRIVE_SCOPE,),
    select_chat: bool = False,
) -> None:
    """Open Google consent and wait at most five minutes on loopback only."""
    if folder_id is not None and scopes != (DRIVE_SCOPE,):
        raise ValueError("Folder selection requires only Drive file scope")
    if select_chat and (folder_id is not None or scopes != (DRIVE_SCOPE,)):
        raise ValueError(
            "Chat selection requires only Drive file scope and no folder selection"
        )
    config = json.loads(client_path.read_text(encoding="utf-8"))
    installed = config.get("installed", {})
    if (
        installed.get("auth_uri") != "https://accounts.google.com/o/oauth2/auth"
        or installed.get("token_uri") != "https://oauth2.googleapis.com/token"
    ):
        raise ValueError("Unexpected Google OAuth endpoints")
    flow = InstalledAppFlow.from_client_config(
        config, scopes=list(scopes), autogenerate_code_verifier=True
    )
    # Bound network requests as well as the interactive callback wait.
    original_request = flow.oauth2session.request

    def timed_request(method: str, url: str, **kwargs: object) -> object:
        kwargs.setdefault("timeout", 30)
        return original_request(method, url, **kwargs)

    flow.oauth2session.request = timed_request
    picker_options: dict[str, str] = {}
    if select_chat:
        # Let users see archives and other files instead of an unexplained empty
        # picker. The intake step still accepts only supported text exports.
        picker_options = {"trigger_onepick": "true"}
    if folder_id is not None:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", folder_id):
            raise ValueError("Invalid folder identifier")
        picker_options = {
            "trigger_onepick": "true",
            "allow_folder_selection": "true",
            "mimetypes": "application/vnd.google-apps.folder",
            "file_ids": folder_id,
        }
    credentials = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        timeout_seconds=300,
        authorization_prompt_message=None,
        success_message="Google sign-in received. Return to the app for confirmation.",
        prompt="consent",
        access_type="offline",
        **picker_options,
    )
    if folder_id is not None:
        verify_folder(folder_id, credentials.token)
    save_token(token_path, credentials.to_json())


def main() -> int:
    """Run interactive sign-in; errors never expose tokens or callback URLs."""
    # OAuth library diagnostics can contain sensitive URLs. This isolated command
    # emits only our safe status messages, even if a parent enables debug logging.
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--select-folder", action="store_true")
    selection.add_argument("--select-chat", action="store_true")
    arguments = parser.parse_args()
    logging.disable(logging.CRITICAL)
    print(
        "Opening Google sign-in. Choose your account and review the access request.",
        flush=True,
    )
    try:
        folder_id = None
        if arguments.select_folder:
            pilot = json.loads((PRIVATE / "pilot.json").read_text(encoding="utf-8"))
            folder_id = pilot["drive_folder_id"]
            if not isinstance(folder_id, str):
                raise ValueError("Missing folder identifier")
        connect(
            PRIVATE / "google-oauth-client.json",
            PRIVATE / "google-token.json",
            folder_id,
            select_chat=arguments.select_chat,
        )
    except Exception as error:
        # CLI boundary: do not expose provider errors that may contain credentials.
        print(f"Sign-in failed ({type(error).__name__}). No upload attempted.")
        return 1
    if arguments.select_chat:
        print(
            "Google file selection finished. Check Google Drive to verify accessible exports."
        )
    elif arguments.select_folder:
        print(
            "Google sign-in saved. Destination folder verified writable. No files uploaded."
        )
    else:
        print(
            "Google sign-in saved locally. Folder access is not yet verified. No files uploaded."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
