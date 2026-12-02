"""Durable, immutable JSON export batches and their message membership."""

import json
import sqlite3
import uuid
from datetime import UTC, datetime

MAX_PAYLOAD = 4 * 1024 * 1024


def initialise(connection: sqlite3.Connection) -> None:
    """Add upload tables without changing existing captured evidence."""
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS uploads (
          export_id TEXT PRIMARY KEY, group_id TEXT NOT NULL,
          folder_id TEXT NOT NULL, payload BLOB NOT NULL,
          drive_id TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'pending',
          attempts INTEGER NOT NULL DEFAULT 0, error TEXT,
          created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS upload_members (
          export_id TEXT NOT NULL, group_id TEXT NOT NULL,
          fingerprint TEXT NOT NULL, occurrence INTEGER NOT NULL,
          PRIMARY KEY (group_id, fingerprint, occurrence));
        """
    )
    if "kind" not in {
        row[1] for row in connection.execute("PRAGMA table_info(uploads)")
    }:
        connection.execute(
            "ALTER TABLE uploads ADD COLUMN kind TEXT NOT NULL DEFAULT 'messages'"
        )
        connection.commit()


def prepare_batch(
    connection: sqlite3.Connection, group_id: str, folder_id: str
) -> str | None:
    """Snapshot up to 100 uncopied messages; commit the payload before networking.

    These are unreviewed source records, not approved impact results. Original
    exports remain local. Membership prevents including messages in later batches.
    """
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT m.fingerprint, m.occurrence, m.timestamp, m.sender, m.body, "
            "m.review_status FROM messages m WHERE m.group_id=? AND NOT EXISTS "
            "(SELECT 1 FROM upload_members u WHERE u.group_id=m.group_id "
            "AND u.fingerprint=m.fingerprint AND u.occurrence=m.occurrence) "
            "ORDER BY m.rowid LIMIT 100",
            (group_id,),
        ).fetchall()
        if not rows:
            return None
        export_id = uuid.uuid4().hex
        created_at = datetime.now(UTC).isoformat()
        records: list[dict[str, object]] = []
        payload = b""
        for fingerprint, occurrence, timestamp, sender, body, review_status in rows:
            record = {
                "fingerprint": fingerprint,
                "occurrence": occurrence,
                "source_message_id": None,
                "source_timestamp": timestamp,
                "sender": sender,
                "text": body,
                "review_status": review_status,
                "media_status": "not_collected_text_export",
                "evidence": [
                    {
                        "import_digest": digest,
                        "position": position,
                        "received_at": received_at,
                    }
                    for digest, position, received_at in connection.execute(
                        "SELECT e.digest, e.position, i.received_at FROM evidence e "
                        "JOIN imports i ON i.group_id=e.group_id AND i.digest=e.digest "
                        "WHERE e.group_id=? AND e.fingerprint=? AND e.occurrence=? "
                        "ORDER BY e.digest, e.position",
                        (group_id, fingerprint, occurrence),
                    )
                ],
            }
            candidate = json.dumps(
                {
                    "schema_version": 1,
                    "export_id": export_id,
                    "group_id": group_id,
                    "created_at": created_at,
                    "record_type": "unreviewed_source_messages",
                    "messages": [*records, record],
                },
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8")
            if len(candidate) > MAX_PAYLOAD:
                if not records:
                    raise ValueError("A message exceeds the upload batch size limit")
                break
            records.append(record)
            payload = candidate
        connection.execute(
            "INSERT INTO uploads (export_id, group_id, folder_id, payload, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (export_id, group_id, folder_id, payload, created_at),
        )
        for record in records:
            identity = (group_id, record["fingerprint"], record["occurrence"])
            connection.execute(
                "INSERT INTO upload_members VALUES (?, ?, ?, ?)", (export_id, *identity)
            )
            connection.execute(
                "UPDATE messages SET upload_status='queued' WHERE group_id=? "
                "AND fingerprint=? AND occurrence=?",
                identity,
            )
        return export_id


def acknowledge(connection: sqlite3.Connection, export_id: str) -> None:
    """Atomically mark the batch and its messages uploaded after verification."""
    with connection:
        connection.execute(
            "UPDATE uploads SET status='complete', error=NULL WHERE export_id=?",
            (export_id,),
        )
        kind = connection.execute(
            "SELECT kind FROM uploads WHERE export_id=?", (export_id,)
        ).fetchone()[0]
        if kind == "translations":
            connection.execute(
                "UPDATE translations SET upload_status='uploaded' WHERE translation_id IN "
                "(SELECT translation_id FROM translation_upload_members WHERE export_id=?)",
                (export_id,),
            )
        else:
            connection.execute(
                "UPDATE messages SET upload_status='uploaded' WHERE EXISTS "
                "(SELECT 1 FROM upload_members u WHERE u.export_id=? "
                "AND u.group_id=messages.group_id AND u.fingerprint=messages.fingerprint "
                "AND u.occurrence=messages.occurrence)",
                (export_id,),
            )


def prepare_translation_batch(
    connection: sqlite3.Connection, group_id: str, folder_id: str
) -> str | None:
    """Snapshot linked English records without resending original message bodies."""
    from collector.translation import initialise_translations

    initialise_translations(connection)
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT translation_id,fingerprint,occurrence,model,version,source_hash,"
            "translated_text,flags,completed_at,review_status FROM translations t "
            "WHERE group_id=? AND status='completed' AND NOT EXISTS "
            "(SELECT 1 FROM translation_upload_members u WHERE u.translation_id=t.translation_id) "
            "ORDER BY rowid LIMIT 100",
            (group_id,),
        ).fetchall()
        if not rows:
            return None
        export_id = uuid.uuid4().hex
        records: list[dict[str, object]] = []
        payload = b""
        for row in rows:
            (
                translation_id,
                fingerprint,
                occurrence,
                model,
                version,
                source_hash,
                english,
                flags,
                completed_at,
                review_status,
            ) = row
            record = dict(
                translation_id=translation_id,
                fingerprint=fingerprint,
                occurrence=occurrence,
                provider="google_cloud_translation",
                model=model,
                version=version,
                source_hash=source_hash,
                source_language="kn",
                target_language="en",
                english_text=english,
                review_flags=json.loads(flags),
                completed_at=completed_at,
                review_status=review_status,
            )
            candidate = json.dumps(
                {
                    "schema_version": 1,
                    "export_id": export_id,
                    "group_id": group_id,
                    "record_type": "unreviewed_translations",
                    "translations": [*records, record],
                },
                ensure_ascii=False,
                indent=2,
            ).encode()
            if len(candidate) > MAX_PAYLOAD:
                if not records:
                    raise ValueError("Translation exceeds batch limit")
                break
            records.append(record)
            payload = candidate
        connection.execute(
            "INSERT INTO uploads (export_id,group_id,folder_id,payload,created_at,kind) VALUES (?,?,?,?,?,'translations')",
            (export_id, group_id, folder_id, payload, datetime.now(UTC).isoformat()),
        )
        for record in records:
            connection.execute(
                "INSERT INTO translation_upload_members VALUES (?,?)",
                (record["translation_id"], export_id),
            )
            connection.execute(
                "UPDATE translations SET upload_status='queued' WHERE translation_id=?",
                (record["translation_id"],),
            )
        return export_id
