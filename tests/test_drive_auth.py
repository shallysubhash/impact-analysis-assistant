"""Test credential persistence and consent configuration using fake values only."""

import json
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

from collector.drive_auth import DRIVE_SCOPE, connect, save_token, verify_folder


@pytest.mark.parametrize("writable", [True, False])
def test_folder_permission_checked(writable: bool) -> None:
    payload = json.dumps(
        {
            "id": "synthetic-folder",
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
            "capabilities": {"canAddChildren": writable},
        }
    ).encode()
    with patch("collector.drive_auth.urlopen", return_value=BytesIO(payload)):
        if writable:
            verify_folder("synthetic-folder", "fake-token")
        else:
            with pytest.raises(ValueError):
                verify_folder("synthetic-folder", "fake-token")


def test_token_replacement_and_rejected_missing_refresh(tmp_path: Path) -> None:
    destination = tmp_path / "token.json"
    save_token(destination, '{"refresh_token":"synthetic"}')
    with pytest.raises(ValueError):
        save_token(destination, '{"token":"synthetic"}')
    assert json.loads(destination.read_text())["refresh_token"] == "synthetic"
    assert list(tmp_path.glob("*.tmp")) == []


def test_failed_replace_preserves_previous_token(tmp_path: Path) -> None:
    destination = tmp_path / "token.json"
    destination.write_text("previous")
    with patch("collector.drive_auth.os.replace", side_effect=OSError):
        with pytest.raises(OSError):
            save_token(destination, '{"refresh_token":"synthetic"}')
    assert destination.read_text() == "previous"
    assert list(tmp_path.glob("*.tmp")) == []


def test_sign_in_requests_only_per_file_access(tmp_path: Path) -> None:
    client = tmp_path / "client.json"
    client.write_text(
        json.dumps(
            {
                "installed": {
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        )
    )
    with patch("collector.drive_auth.InstalledAppFlow") as factory:
        flow = factory.from_client_config.return_value
        flow.run_local_server.return_value.to_json.return_value = (
            '{"refresh_token":"fake"}'
        )
        connect(client, tmp_path / "token.json")
        assert factory.from_client_config.call_args.kwargs["scopes"] == [DRIVE_SCOPE]
        assert flow.run_local_server.call_args.kwargs["host"] == "127.0.0.1"
        assert flow.run_local_server.call_args.kwargs["timeout_seconds"] == 300


def test_invalid_endpoint_never_opens_browser(tmp_path: Path) -> None:
    client = tmp_path / "client.json"
    client.write_text('{"installed":{"auth_uri":"https://example.invalid"}}')
    with patch("collector.drive_auth.InstalledAppFlow") as factory:
        with pytest.raises(ValueError):
            connect(client, tmp_path / "token.json")
        factory.from_client_config.assert_not_called()


def test_chat_picker_shows_files_without_widening_scope(tmp_path: Path) -> None:
    client = tmp_path / "client.json"
    client.write_text(
        json.dumps(
            {
                "installed": {
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        )
    )
    with patch("collector.drive_auth.InstalledAppFlow") as factory:
        flow = factory.from_client_config.return_value
        flow.run_local_server.return_value.to_json.return_value = (
            '{"refresh_token":"fake"}'
        )
        connect(client, tmp_path / "token.json", select_chat=True)
        options = flow.run_local_server.call_args.kwargs
        assert options["trigger_onepick"] == "true"
        assert "mimetypes" not in options
        assert "allow_folder_selection" not in options
        assert factory.from_client_config.call_args.kwargs["scopes"] == [DRIVE_SCOPE]
        assert (tmp_path / "token.json").exists()


def test_cancelled_chat_picker_preserves_token(tmp_path: Path) -> None:
    client = tmp_path / "client.json"
    client.write_text(
        json.dumps(
            {
                "installed": {
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        )
    )
    token = tmp_path / "token.json"
    token.write_text("previous-token")
    with patch("collector.drive_auth.InstalledAppFlow") as factory:
        factory.from_client_config.return_value.run_local_server.side_effect = (
            TimeoutError
        )
        with pytest.raises(TimeoutError):
            connect(client, token, select_chat=True)
    assert token.read_text() == "previous-token"
