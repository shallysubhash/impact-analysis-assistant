"""Synthetic checks for cached local translation exports."""

import json
from datetime import UTC
from pathlib import Path
from unittest.mock import patch

import pytest

from collector.importer import import_export
from collector.local_translations import translate_and_export
from collector.translation_client import TranslationError


class Translator:
    model = "synthetic-model"
    calls = 0
    fail = False

    def translate(self, text: str) -> str:
        self.calls += 1
        if self.fail:
            raise TranslationError("synthetic_failure")
        return "A meeting took place."


def seed(private: Path) -> None:
    source = private / "synthetic.txt"
    source.write_text("11/12/2026, 10:00 - Demo: ಸಭೆ ನಡೆಯಿತು.\n", encoding="utf-8")
    import_export(
        source,
        private / "state.sqlite3",
        group_id="demo",
        approved_groups={"demo"},
        day_first=False,
        source_zone=UTC,
    )


def test_cached_export_and_failed_write_recovery(tmp_path: Path) -> None:
    seed(tmp_path)
    provider = Translator()
    with patch("collector.local_translations.os.replace", side_effect=OSError):
        with pytest.raises(OSError):
            translate_and_export(tmp_path, provider, "demo")
    assert provider.calls == 1
    result = translate_and_export(tmp_path, provider, "demo")
    assert result["completed"] == 0
    assert result["files_saved"] == 1
    files = list((tmp_path / "translated").glob("*.json"))
    record = json.loads(files[0].read_text(encoding="utf-8"))
    assert record["original_text"] == "ಸಭೆ ನಡೆಯಿತು."
    assert record["english_text"] == "A meeting took place."
    assert record["source_reference"]["group_id"] == "demo"
    assert record["review_status"] == "pending"
    assert translate_and_export(tmp_path, provider, "demo")["files_saved"] == 0
    assert provider.calls == 1


def test_failed_translation_is_not_exported(tmp_path: Path) -> None:
    seed(tmp_path)
    provider = Translator()
    provider.fail = True
    result = translate_and_export(tmp_path, provider, "demo")
    assert result["failed"] == 1
    assert list((tmp_path / "translated").glob("*.json")) == []
    provider.fail = False
    assert (
        translate_and_export(tmp_path, provider, "demo", retry_failed=True)[
            "files_saved"
        ]
        == 1
    )
