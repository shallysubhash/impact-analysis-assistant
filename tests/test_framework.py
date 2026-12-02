"""Check the explicit demo allowlist and source eligibility."""

import json
from pathlib import Path

import pytest

from impact_framework import DEMO_IDS, REFERENCE, load_demo_framework


def test_demo_uses_only_chosen_source_rows() -> None:
    entries = load_demo_framework()
    assert tuple(entry.id for entry in entries) == DEMO_IDS
    assert len(entries) == 10
    assert all(entry.source_page in {1, 3, 4} for entry in entries)
    assert "community meetings" in entries[0].output_indicator.lower()
    assert "trained" in entries[1].output_indicator.lower()
    assert "youth" in entries[2].output_indicator.lower()


@pytest.mark.parametrize("change", ["missing", "not_yes", "duplicate"])
def test_demo_fails_closed_on_changed_source(tmp_path: Path, change: str) -> None:
    document = json.loads(REFERENCE.read_text(encoding="utf-8"))
    row = next(row for row in document["entries"] if row["id"] == DEMO_IDS[0])
    if change == "missing":
        document["entries"].remove(row)
    elif change == "not_yes":
        row["karnataka"] = ""
    else:
        document["entries"].append(row.copy())
    fixture = tmp_path / "framework.json"
    fixture.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError):
        load_demo_framework(fixture)
