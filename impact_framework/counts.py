"""Conservative meeting counts from explicit report evidence."""

import re
from collections import Counter
from typing import Any


def reported_meeting_summary(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Count reports describing a held meeting, with provisional event identity."""
    events: dict[str, dict[str, Any]] = {}
    excluded: list[str] = []
    for report in reports:
        identifier = report.get("record_id", report.get("id"))
        details = report.get("activity_details")
        if not isinstance(identifier, str) or not isinstance(details, dict):
            continue
        text = str(report.get("english_translation") or "")
        if identifier not in meeting_report_ids([report]):
            continue
        fields = {}
        for line in text.splitlines():
            if ":" in line:
                label, value = line.split(":", 1)
                fields[label.strip().casefold()] = value.strip()
        held = bool(
            re.search(
                r"\b(?:meeting (?:was |is )?(?:held|conducted)|meeting took place)\b",
                text,
                re.I,
            )
            or details.get("activity_status") in {"completed", "reported_as_held"}
            or (
                re.search(r"\bmeeting\b", text, re.I)
                and any(
                    fields.get(label)
                    for label in (
                        "venue of the meeting",
                        "meeting led by",
                        "presided by",
                        "presided over by",
                    )
                )
                and any(
                    fields.get(label)
                    for label in (
                        "topics discussed",
                        "topic of discussion",
                        "decisions made",
                    )
                )
            )
        )
        if not held:
            excluded.append(identifier)
            continue
        names = [
            item.get("english")
            for item in details.get("named_villages", [])
            if isinstance(item, dict) and isinstance(item.get("english"), str)
        ]
        village = str(names[0]).strip() if len(names) == 1 else "Unknown"
        evidence = details.get("meeting_evidence") or {}
        reference = evidence.get("event_reference") or fields.get("meeting reference")
        key = (
            f"event:{str(reference).strip().casefold()}"
            if reference
            else f"report:{identifier}"
        )
        date = details.get("activity_date") or fields.get("meeting date")
        topic = (
            details.get("activity")
            or fields.get("topic of discussion")
            or fields.get("topics discussed")
            or fields.get("topic")
        )
        event = events.setdefault(
            key,
            {
                "village": village,
                "date": date or "Date not recorded",
                "activity": topic or "Meeting reported",
                "report_ids": [],
                "unique_verified": bool(reference),
            },
        )
        event["report_ids"].append(identifier)
        if event["village"].casefold() != village.casefold():
            event["village"] = "Unknown"
    counts = Counter(
        event["village"] for event in events.values() if event["village"] != "Unknown"
    )
    return {
        "total": len(events),
        "villages": dict(sorted(counts.items())),
        "unknown_village": sum(
            event["village"] == "Unknown" for event in events.values()
        ),
        "events": list(events.values()),
        "excluded_report_ids": excluded,
        "unverified_identity": sum(
            not event["unique_verified"] for event in events.values()
        ),
    }


def completed_meeting_summary(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Count explicitly completed single events; ambiguous records stay uncounted."""
    events: dict[str, dict[str, Any]] = {}
    unclear: list[str] = []
    planned: list[str] = []
    for report in reports:
        identifier = str(report.get("record_id", report.get("id", "")))
        if identifier not in meeting_report_ids([report]):
            continue
        details = report.get("activity_details", {})
        text = str(report.get("english_translation", ""))
        fields = {}
        for line in text.splitlines():
            if ":" in line:
                label, value = line.split(":", 1)
                fields[label.strip().casefold()] = value.strip()
        status = details.get("activity_status")
        held = bool(
            re.search(
                r"\b(?:a|the) meeting (?:was )?(?:held|conducted|completed)\b",
                text,
                re.I,
            )
        )
        if (
            status == "planned"
            or not held
            and status not in {"completed", "reported_as_held"}
        ):
            if re.search(r"\b(?:planned|will|preparations|proposed)\b", text, re.I):
                planned.append(identifier)
            else:
                unclear.append(identifier)
            continue
        villages = details.get("named_villages", [])
        names = [
            v.get("english")
            for v in villages
            if isinstance(v, dict) and isinstance(v.get("english"), str)
        ]
        evidence = details.get("meeting_evidence") or {}
        reference = evidence.get("event_reference") or fields.get("meeting reference")
        date = details.get("activity_date") or fields.get("meeting date")
        # A message timestamp or reporting period is not an event date.
        if (
            len(names) != 1
            or not reference
            or (details.get("verified_event_count") != 1 and not held)
        ):
            unclear.append(identifier)
            continue
        key = str(reference).strip().casefold()
        village = str(names[0]).strip()
        if key in events:
            if events[key]["village"].casefold() != village.casefold():
                events[key]["conflict"] = True
            events[key]["report_ids"].append(identifier)
        else:
            events[key] = {
                "reference": reference,
                "village": village,
                "date": date or "Unknown",
                "report_ids": [identifier],
                "conflict": False,
            }
    included = []
    for event in events.values():
        if event["conflict"]:
            unclear.extend(event["report_ids"])
        else:
            included.append(event)
    counts = Counter(event["village"] for event in included)
    return {
        "total": len(included),
        "villages": dict(sorted(counts.items())),
        "events": included,
        "unclear_report_ids": sorted(set(unclear)),
        "planned_report_ids": sorted(set(planned)),
    }


def meeting_report_ids(reports: list[dict[str, Any]]) -> list[str]:
    """Return IDs of reports that mention meetings, without claiming unique events."""
    ids: dict[str, None] = {}
    for report in reports:
        report_id = report.get("record_id", report.get("id"))
        details = report.get("activity_details")
        if not isinstance(report_id, str) or not isinstance(details, dict):
            continue
        text = " ".join(
            value
            for value in (
                report.get("english_translation"),
                report.get("original_text"),
                details.get("activity"),
            )
            if isinstance(value, str)
        )
        if re.search(r"\bmeetings?\b|ಸಭೆ", text, flags=re.IGNORECASE):
            ids.setdefault(report_id, None)
    return list(ids)


def supported_meetings(reports: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Return distinct completed climate meetings with documented capacity evidence.

    Each eligible report must identify exactly one event and supply separate,
    nonempty evidence for completion, climate purpose, and capacity building.
    Text mentions and indicator suggestions alone do not qualify.
    """
    unique: dict[str, tuple[str, str, str]] = {}
    for report in reports:
        details = report.get("activity_details")
        report_id = report.get("record_id", report.get("id"))
        if not isinstance(details, dict) or not isinstance(report_id, str):
            continue
        evidence = details.get("meeting_evidence")
        if (
            details.get("activity_status") != "completed"
            or details.get("verified_event_count") != 1
            or not isinstance(evidence, dict)
        ):
            continue
        fields = ("event_reference", "completion", "climate", "capacity")
        if not all(
            isinstance(evidence.get(field), str) and evidence[field].strip()
            for field in fields
        ):
            continue
        reference = evidence["event_reference"].strip()
        description = "; ".join(evidence[field].strip() for field in fields[1:])
        unique.setdefault(reference.casefold(), (reference, report_id, description))
    return list(unique.values())
