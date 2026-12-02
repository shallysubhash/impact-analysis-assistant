"""Parse exports and preserve evidence transactionally without network access."""

import hashlib
import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timezone
from pathlib import Path

MAX_BYTES = 20 * 1024 * 1024
HEADER = re.compile(
    r"^\[?(?P<date>\d{1,2}/\d{1,2}/\d{2,4}), "
    r"(?P<time>\d{1,2}:\d{2}(?::\d{2})?(?:\s?[APap][Mm])?)"
    r"(?:\] | - )(?P<body>.*)$"
)


@dataclass(frozen=True)
class Message:
    """Source text is retained; timestamps are interpreted using explicit settings."""

    timestamp: str
    sender: str | None
    text: str


@dataclass(frozen=True)
class ImportResult:
    """Operational counts, safe to display without private contents."""

    new_messages: int
    overlapping_messages: int
    repeated_file: bool


def parse_export(text: str, *, day_first: bool, source_zone: timezone) -> list[Message]:
    """Read Android/iOS slash-date text exports; reject unrecognised preambles."""
    messages: list[Message] = []
    timestamp: str | None = None
    body: list[str] = []

    def finish() -> None:
        if timestamp is not None:
            content = "\n".join(body)
            sender, separator, message_text = content.partition(": ")
            messages.append(
                Message(
                    timestamp,
                    sender if separator else None,
                    message_text if separator else content,
                )
            )

    for number, line in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        # Directional markers affect header recognition only, never stored bodies.
        match = HEADER.match(line.lstrip("\u200e\u200f"))
        if not match:
            if timestamp is None:
                if not line.strip():
                    continue
                raise ValueError(f"Unrecognised export header at line {number}")
            if re.match(r"^\[?\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4},", line):
                raise ValueError(f"Unsupported message header at line {number}")
            body.append(line)
            continue
        finish()
        date = match["date"]
        clock = match["time"].replace("\u202f", " ").replace("\u00a0", " ").upper()
        clock = re.sub(r"\s*([AP]M)$", r" \1", clock)
        year_format = "%Y" if len(date.split("/")[-1]) == 4 else "%y"
        date_format = ("%d/%m/" if day_first else "%m/%d/") + year_format
        time_format = "%I:%M" if clock.endswith(("AM", "PM")) else "%H:%M"
        if clock.count(":") == 2:
            time_format += ":%S"
        if clock.endswith(("AM", "PM")):
            time_format += " %p"
        try:
            parsed = datetime.strptime(
                f"{date} {clock}", f"{date_format} {time_format}"
            )
        except ValueError:
            raise ValueError(f"Invalid timestamp at line {number}") from None
        timestamp = parsed.replace(tzinfo=source_zone).astimezone(UTC).isoformat()
        body = [match["body"]]
    finish()
    if not messages:
        raise ValueError("Export contains no recognised messages")
    return messages


def import_export(
    source: Path,
    database: Path,
    *,
    group_id: str,
    approved_groups: set[str],
    day_first: bool,
    source_zone: timezone,
) -> ImportResult:
    """Retain original bytes and overlap candidates atomically in a private database.

    Export files lack native IDs: group identity is operator-attested. Fingerprints
    are provisional matches, not proof of identity. All messages need review.
    """
    if not group_id or group_id not in approved_groups:
        raise ValueError("Group is not approved")
    if source.suffix.lower() != ".txt":
        raise ValueError("Select an uncompressed UTF-8 .txt export")
    with source.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Export exceeds the 20 MiB limit")
    try:
        decoded = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Export must use UTF-8 encoding") from None
    messages = parse_export(decoded, day_first=day_first, source_zone=source_zone)
    digest = hashlib.sha256(raw).hexdigest()
    settings = json.dumps([day_first, str(source_zone)])
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=10)
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS imports (
              group_id TEXT, digest TEXT, settings TEXT NOT NULL,
              original BLOB NOT NULL, received_at TEXT NOT NULL,
              PRIMARY KEY (group_id, digest));
            CREATE TABLE IF NOT EXISTS messages (
              group_id TEXT, fingerprint TEXT, occurrence INTEGER,
              timestamp TEXT NOT NULL, sender TEXT, body TEXT NOT NULL,
              review_status TEXT NOT NULL DEFAULT 'pending',
              upload_status TEXT NOT NULL DEFAULT 'pending',
              PRIMARY KEY (group_id, fingerprint, occurrence));
            CREATE TABLE IF NOT EXISTS evidence (
              group_id TEXT, digest TEXT, position INTEGER,
              fingerprint TEXT NOT NULL, occurrence INTEGER NOT NULL,
              PRIMARY KEY (group_id, digest, position));
            """
        )
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute(
            "SELECT settings FROM imports WHERE group_id=? AND digest=?",
            (group_id, digest),
        ).fetchone()
        if previous:
            if previous[0] != settings:
                raise ValueError("Export already imported with different date settings")
            return ImportResult(0, len(messages), True)
        connection.execute(
            "INSERT INTO imports VALUES (?, ?, ?, ?, ?)",
            (group_id, digest, settings, raw, datetime.now(UTC).isoformat()),
        )
        occurrences: Counter[str] = Counter()
        added = 0
        for position, message in enumerate(messages):
            identity = json.dumps(
                [group_id, message.timestamp, message.sender, message.text],
                ensure_ascii=False,
            )
            fingerprint = hashlib.sha256(identity.encode("utf-8")).hexdigest()
            occurrences[fingerprint] += 1
            occurrence = occurrences[fingerprint]
            cursor = connection.execute(
                "INSERT OR IGNORE INTO messages "
                "(group_id, fingerprint, occurrence, timestamp, sender, body) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    group_id,
                    fingerprint,
                    occurrence,
                    message.timestamp,
                    message.sender,
                    message.text,
                ),
            )
            added += cursor.rowcount
            connection.execute(
                "INSERT INTO evidence VALUES (?, ?, ?, ?, ?)",
                (group_id, digest, position, fingerprint, occurrence),
            )
        connection.commit()
        return ImportResult(added, len(messages) - added, False)
    finally:
        connection.close()
