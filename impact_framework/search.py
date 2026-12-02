"""Local filters for report JSON; searching never calls an external service."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ReportQuery:
    """Optional exact-place, topic and month/day interval filters."""

    place: str | None = None
    topic: str | None = None
    period_start: tuple[int, int] | None = None
    period_end: tuple[int, int] | None = None


def _normalise(value: str) -> str:
    """Case-fold and collapse whitespace while retaining Kannada characters."""
    return " ".join(value.casefold().split())


def _day_number(month: int, day: int) -> int:
    """Convert month/day to a stable leap-year ordinal for yearless periods."""
    from datetime import date

    return date(2000, month, day).timetuple().tm_yday


def _period_overlaps(
    record: dict[str, Any], start: tuple[int, int], end: tuple[int, int]
) -> bool:
    period = record.get("reporting_period")
    if not isinstance(period, dict):
        return False
    try:
        record_start = _day_number(period["start_month"], period["start_day"])
        record_end = _day_number(period["end_month"], period["end_day"])
        query_start = _day_number(*start)
        query_end = _day_number(*end)
    except (KeyError, TypeError, ValueError):
        return False
    # Split intervals crossing year-end instead of guessing a reporting year.
    record_parts = (
        [(record_start, record_end)]
        if record_start <= record_end
        else [(record_start, 366), (1, record_end)]
    )
    query_parts = (
        [(query_start, query_end)]
        if query_start <= query_end
        else [(query_start, 366), (1, query_end)]
    )
    return any(max(a, c) <= min(b, d) for a, b in record_parts for c, d in query_parts)


def search_reports(
    reports: list[dict[str, Any]], query: ReportQuery
) -> list[dict[str, Any]]:
    """Search supplied report records using stored Kannada and English fields.

    A named place matches only an explicit village or Gram Panchayat field.
    Aggregate reports with unnamed places do not match every place implicitly.
    """
    if (query.period_start is None) != (query.period_end is None):
        raise ValueError("Provide both reporting-period boundaries")
    if query.period_start is not None and query.period_end is not None:
        _day_number(query.period_start[0], query.period_start[1])
        _day_number(query.period_end[0], query.period_end[1])
    place_query = _normalise(query.place) if query.place else None
    topic_query = _normalise(query.topic) if query.topic else None
    matches = []
    for report in reports:
        details = report.get("activity_details")
        if not isinstance(details, dict):
            continue
        if place_query:
            places: list[str] = []
            for key in ("gram_panchayats", "named_villages"):
                values = details.get(key)
                if isinstance(values, list):
                    for value in values:
                        if isinstance(value, dict):
                            places.extend(
                                v
                                for v in (value.get("original"), value.get("english"))
                                if isinstance(v, str)
                            )
            if not any(_normalise(place) == place_query for place in places):
                continue
        if topic_query:
            topics = details.get("topics")
            text = _normalise(
                " ".join(str(topic) for topic in topics)
                if isinstance(topics, list)
                else ""
            )
            # Match translated and source message text to support natural topic terms.
            text += " " + _normalise(str(report.get("english_translation", "")))
            text += " " + _normalise(str(report.get("original_text", "")))
            if topic_query not in text:
                continue
        if (
            query.period_start
            and query.period_end
            and not _period_overlaps(details, query.period_start, query.period_end)
        ):
            continue
        matches.append(report)
    return matches


def load_reports(path: Path) -> list[dict[str, Any]]:
    """Load a local JSON report collection and validate its basic structure."""
    document = json.loads(path.read_text(encoding="utf-8"))
    reports = document.get("reports") if isinstance(document, dict) else None
    if not isinstance(reports, list) or any(
        not isinstance(row, dict) for row in reports
    ):
        raise ValueError("Report JSON must contain a reports array")
    return reports


def parse_period(value: str) -> tuple[int, int]:
    """Parse a user-entered month/day such as 09-12, without inventing a year."""
    match = re.fullmatch(r"(\d{1,2})-(\d{1,2})", value)
    if not match:
        raise ValueError("Use MM-DD for period boundaries; do not add an assumed year")
    month, day = map(int, match.groups())
    _day_number(month, day)
    return month, day
