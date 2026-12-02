"""Verified Karnataka reference rows and an explicit ten-row demo scope."""

import json
from dataclasses import dataclass
from pathlib import Path

REFERENCE = Path(__file__).with_name("karnataka_yes.json")
DEMO_IDS = (
    "KA-P04-R06",
    "KA-P04-R04",
    "KA-P04-R12",
    "KA-P01-R04",
    "KA-P01-R07",
    "KA-P03-R03",
    "KA-P04-R01",
    "KA-P04-R08",
    "KA-P04-R10",
    "KA-P04-R11",
)


@dataclass(frozen=True)
class FrameworkEntry:
    """One source output row, which can contain several numbered indicators."""

    id: str
    strategy: str
    activity_type: str
    activities: str
    output: str
    output_indicator: str
    method: str
    source_page: int
    source_table_row: int


def load_demo_framework(path: Path = REFERENCE) -> tuple[FrameworkEntry, ...]:
    """Return only the ten chosen Yes-marked rows, failing on missing data."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1 or document.get("scope") != "Karnataka":
        raise ValueError("Unsupported framework reference")
    entries = document.get("entries")
    if not isinstance(entries, list):
        raise ValueError("Missing framework entries")
    selected: dict[str, FrameworkEntry] = {}
    seen: set[str] = set()
    for row in entries:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError("Invalid framework entry")
        identifier = row["id"]
        if identifier in seen:
            raise ValueError("Duplicate framework ID")
        seen.add(identifier)
        if row.get("karnataka") != "Yes":
            raise ValueError("Reference includes a row outside Karnataka Yes scope")
        if identifier not in DEMO_IDS:
            continue
        fields = (
            "strategy",
            "activity_type",
            "activities",
            "output",
            "output_indicator",
            "method",
        )
        if any(
            not isinstance(row.get(field), str) or not row[field].strip()
            for field in fields
        ):
            raise ValueError("Incomplete demo row")
        if (
            type(row.get("source_page")) is not int
            or type(row.get("source_table_row")) is not int
        ):
            raise ValueError("Missing source location")
        selected[identifier] = FrameworkEntry(
            id=identifier,
            strategy=row["strategy"],
            activity_type=row["activity_type"],
            activities=row["activities"],
            output=row["output"],
            output_indicator=row["output_indicator"],
            method=row["method"],
            source_page=row["source_page"],
            source_table_row=row["source_table_row"],
        )
    if set(selected) != set(DEMO_IDS):
        raise ValueError("A required demo row is missing")
    return tuple(selected[identifier] for identifier in DEMO_IDS)
