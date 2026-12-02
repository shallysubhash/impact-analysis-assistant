"""Local-only views of translated messages; extract explicitly labelled fields."""

import json
import re
from pathlib import Path
from typing import Any


def load_translated_reports(folder: Path) -> list[dict[str, Any]]:
    """Preserve source text and leave unlabelled or ambiguous information unknown."""
    reports = []
    for path in sorted(folder.glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("record_type") != "unreviewed_translation":
            continue
        english = row.get("english_text")
        original = row.get("original_text")
        identifier = row.get("translation_id")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (english, original, identifier)
        ):
            raise ValueError("Incomplete translation record")
        fields = {}
        for line in english.splitlines():
            if ":" in line:
                label, value = line.split(":", 1)
                fields[label.strip().casefold()] = value.strip()

        def places(
            *labels: str, fields: dict[str, str] = fields
        ) -> list[dict[str, str]]:
            value = next((fields[label] for label in labels if fields.get(label)), "")
            # Only plain name lists, not coverage descriptions or aggregate counts.
            if re.search(
                r"\b(all|villages|especially|meeting|panchayats)\b|\d", value, re.I
            ):
                return []
            return [
                {"english": item.strip().strip(".")}
                for item in re.split(r",|;|\band\b|&", value)
                if item.strip()
            ]

        topic = fields.get("topic of discussion", fields.get("topic", ""))
        reports.append(
            {
                "record_id": "NGO-" + identifier,
                "synthetic": False,
                "original_text": original,
                "english_translation": english,
                "source_reference": row.get("source_reference"),
                "message_timestamp": row.get("timestamp"),
                "activity_details": {
                    "gram_panchayats": places("gram panchayat", "gram panchayat name"),
                    "named_villages": places(
                        "village name", "name of village", "village"
                    ),
                    "activity": None,
                    "activity_status": "unknown",
                    "activity_date": None,
                    "participants": None,
                    "topics": [topic] if topic else [],
                    "decisions": [fields["decisions"]]
                    if fields.get("decisions")
                    else [],
                    "planned_actions": [],
                    "verified_event_count": None,
                    "extraction_status": "labelled_fields_only_needs_review",
                },
            }
        )
    return reports
