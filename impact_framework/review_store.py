"""Local, append-only staff review decisions for report indicator suggestions."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

DECISIONS = {"approved", "rejected", "needs_clarification"}


def save_review(
    database: Path,
    report_id: str,
    indicator_id: str,
    decision: str,
    reason: str,
    reviewer: str,
    event_reference: str = "",
    count_evidence: str = "",
) -> None:
    """Persist a staff decision without storing report message text."""
    if decision not in DECISIONS:
        raise ValueError("Unsupported review decision")
    if not all(value.strip() for value in (report_id, indicator_id, reason, reviewer)):
        raise ValueError("Report, indicator, reason and reviewer are required")
    if event_reference.strip() or count_evidence.strip():
        if decision != "approved" or indicator_id != "KA-P04-R06":
            raise ValueError(
                "Supported meeting evidence requires an approved meeting match"
            )
        if not event_reference.strip() or not count_evidence.strip():
            raise ValueError(
                "Both event reference and supporting evidence are required"
            )
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY, report_id TEXT NOT NULL,
                indicator_id TEXT NOT NULL, decision TEXT NOT NULL,
                reason TEXT NOT NULL, reviewer TEXT NOT NULL,
                reviewed_at TEXT NOT NULL
            )"""
        )
        cursor = connection.execute(
            "INSERT INTO reviews VALUES (NULL, ?, ?, ?, ?, ?, ?)",
            (
                report_id,
                indicator_id,
                decision,
                reason.strip(),
                reviewer.strip(),
                datetime.now(UTC).isoformat(),
            ),
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS meeting_evidence "
            "(review_id INTEGER PRIMARY KEY, event_reference TEXT, evidence TEXT)"
        )
        if event_reference.strip():
            connection.execute(
                "INSERT INTO meeting_evidence VALUES (?, ?, ?)",
                (
                    cursor.lastrowid,
                    event_reference.strip().casefold(),
                    count_evidence.strip(),
                ),
            )


def supported_meetings(database: Path) -> list[tuple[str, str, str]]:
    """Return distinct approved meetings from latest reviews with explicit evidence."""
    if not database.exists():
        return []
    with closing(sqlite3.connect(database)) as connection:
        if not connection.execute(
            "SELECT name FROM sqlite_master WHERE name='meeting_evidence'"
        ).fetchone():
            return []
        rows = connection.execute(
            "SELECT e.event_reference, r.report_id, e.evidence FROM reviews r "
            "JOIN meeting_evidence e ON e.review_id=r.id "
            "WHERE r.decision='approved' AND r.indicator_id='KA-P04-R06' "
            "AND r.id=(SELECT MAX(r2.id) FROM reviews r2 WHERE "
            "r2.report_id=r.report_id AND r2.indicator_id=r.indicator_id) "
            "ORDER BY r.id DESC"
        ).fetchall()
    unique: dict[str, tuple[str, str, str]] = {}
    for reference, report_id, evidence in rows:
        unique.setdefault(reference, (reference, report_id, evidence))
    return list(unique.values())


def list_reviews(database: Path) -> list[tuple[str, str, str, str, str, str]]:
    """Read saved decisions for display in the staff dashboard."""
    if not database.exists():
        return []
    with closing(sqlite3.connect(database)) as connection, connection:
        return connection.execute(
            "SELECT report_id, indicator_id, decision, reason, reviewer, reviewed_at "
            "FROM reviews ORDER BY id DESC"
        ).fetchall()
