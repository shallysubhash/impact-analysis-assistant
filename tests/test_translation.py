"""Synthetic Kannada fixtures and mocked provider/Drive boundaries only."""

import json
import sqlite3
from datetime import UTC
from pathlib import Path
from unittest.mock import patch

import pytest

from collector.exports import (
    acknowledge,
    initialise,
    prepare_batch,
    prepare_translation_batch,
)
from collector.importer import import_export
from collector.translation import review_flags, translate_pending
from collector.translation_client import GoogleTranslator, TranslationError

KANNADA = "ಸಭೆಯಲ್ಲಿ ೧೫ ಜನರು ಭಾಗವಹಿಸಿದರು."
ENGLISH = "15 people participated in the meeting."


class FakeTranslator:
    model = "projects/synthetic/locations/global/models/general/nmt"

    def __init__(self) -> None:
        self.calls = 0
        self.error: TranslationError | None = None

    def translate(self, text: str) -> str:
        self.calls += 1
        if self.error:
            raise self.error
        return ENGLISH


def setup(tmp_path: Path, group: str = "approved") -> Path:
    source = tmp_path / "synthetic.txt"
    source.write_text(
        f"11/11/2026, 09:00 - Test: {KANNADA}\n11/11/2026, 09:05 - Test: English only\n",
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


def run(
    database: Path,
    provider: FakeTranslator,
    *,
    retry: bool = False,
    version: str = "v1",
) -> dict[str, int]:
    return translate_pending(
        database,
        provider,
        group_id="approved",
        approved_groups={"approved"},
        retry_failed=retry,
        version=version,
        sleep=lambda _: None,
    )


def test_original_preserved_and_cached_across_restarts(tmp_path: Path) -> None:
    database = setup(tmp_path)
    provider = FakeTranslator()
    assert run(database, provider) == {
        "completed": 1,
        "failed": 0,
        "not_applicable": 1,
        "remaining": 0,
    }
    assert run(database, provider)["completed"] == 0
    assert provider.calls == 1
    with sqlite3.connect(database) as c:
        assert c.execute(
            "SELECT body FROM messages ORDER BY rowid LIMIT 1"
        ).fetchone() == (KANNADA,)
        assert c.execute(
            "SELECT translated_text,review_status FROM translations WHERE status='completed'"
        ).fetchone() == (ENGLISH, "pending")


def test_retry_failed_and_version_history(tmp_path: Path) -> None:
    database = setup(tmp_path)
    provider = FakeTranslator()
    provider.error = TranslationError("translation_network_error", True)
    assert run(database, provider)["failed"] == 1
    assert provider.calls == 3
    assert run(database, provider)["failed"] == 1
    assert provider.calls == 3
    provider.error = None
    assert run(database, provider, retry=True)["completed"] == 1
    assert run(database, provider, version="v2")["completed"] == 1
    with sqlite3.connect(database) as c:
        assert c.execute(
            "SELECT COUNT(*) FROM translations WHERE status='completed'"
        ).fetchone() == (2,)


def test_permission_failure_not_retried_and_other_group_excluded(
    tmp_path: Path,
) -> None:
    database = setup(tmp_path)
    setup(tmp_path, "other")
    provider = FakeTranslator()
    provider.error = TranslationError("translation_api_billing_or_permission_required")
    assert run(database, provider)["failed"] == 1
    assert provider.calls == 1
    with sqlite3.connect(database) as c:
        assert c.execute(
            "SELECT COUNT(*) FROM translations WHERE group_id='other'"
        ).fetchone() == (0,)


def test_review_flags_preserve_unicode_digits() -> None:
    assert review_flags(KANNADA, ENGLISH) == ["human_review_required"]
    assert "numbers_changed" in review_flags(KANNADA, "16 people attended")
    assert "kannada_remains" in review_flags(KANNADA, KANNADA)


def test_translation_export_does_not_resend_originals(tmp_path: Path) -> None:
    database = setup(tmp_path)
    with sqlite3.connect(database) as c:
        initialise(c)
        original_id = prepare_batch(c, "approved", "folder")
        assert original_id
        acknowledge(c, original_id)
    run(database, FakeTranslator())
    with sqlite3.connect(database) as c:
        translation_id = prepare_translation_batch(c, "approved", "folder")
        assert translation_id
        payload = json.loads(
            c.execute(
                "SELECT payload FROM uploads WHERE export_id=?", (translation_id,)
            ).fetchone()[0]
        )
        assert payload["translations"][0]["english_text"] == ENGLISH
        assert "messages" not in payload
        acknowledge(c, translation_id)
        assert prepare_translation_batch(c, "approved", "folder") is None
        assert prepare_batch(c, "approved", "folder") is None
        assert c.execute(
            "SELECT upload_status FROM translations WHERE status='completed'"
        ).fetchone() == ("uploaded",)
        assert c.execute("SELECT DISTINCT upload_status FROM messages").fetchall() == [
            ("uploaded",)
        ]


def test_plain_text_kn_to_en_contract(tmp_path: Path) -> None:
    with (
        patch("collector.translation_client.Credentials"),
        patch("collector.translation_client.AuthorizedSession") as factory,
        patch("collector.translation_client.save_token"),
    ):
        response = factory.return_value.request.return_value
        response.status_code = 200
        response.json.return_value = {"translations": [{"translatedText": ENGLISH}]}
        provider = GoogleTranslator("synthetic-project", tmp_path / "fake.json")
        assert provider.translate(KANNADA) == ENGLISH
        arguments = factory.return_value.request.call_args.kwargs
        assert arguments["json"]["contents"] == [KANNADA]
        assert arguments["json"]["mimeType"] == "text/plain"
        assert arguments["json"]["sourceLanguageCode"] == "kn"
        assert arguments["json"]["targetLanguageCode"] == "en"
        assert arguments["allow_redirects"] is False
        response.status_code = 403
        response.json.return_value = {"error": {"message": "PRIVATE CONTENT"}}
        with pytest.raises(
            TranslationError, match="translation_api_billing_or_permission_required"
        ):
            provider.translate(KANNADA)


def test_cloud_requires_explicit_flag_and_does_not_print_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from collector.translation import main

    monkeypatch.setattr(
        "sys.argv",
        [
            "translation",
            "run",
            "--project-id",
            "synthetic-project",
            "--group-id",
            "approved",
            "--approved-group",
            "approved",
        ],
    )
    with patch("collector.translation.GoogleTranslator") as factory:
        with pytest.raises(SystemExit):
            main()
        factory.assert_not_called()
    assert KANNADA not in capsys.readouterr().out
