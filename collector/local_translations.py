"""Export completed translations locally without re-sending cached messages."""

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from collector.translation import Translator, translate_pending
from collector.upload import upload_lock


def export_translations(
    database: Path, destination: Path, group: str, model: str
) -> int:
    """Atomically write one JSON file per completed v1 translation, with originals."""
    destination.mkdir(parents=True, exist_ok=True)
    exported = 0
    with upload_lock(database), closing(sqlite3.connect(database)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT t.translation_id,t.group_id,t.fingerprint,t.occurrence,t.model,"
            "t.version,t.source_language,t.target_language,t.source_hash,"
            "t.translated_text,t.completed_at,t.flags,t.review_status,"
            "m.timestamp,m.body FROM translations t JOIN messages m ON "
            "t.group_id=m.group_id AND t.fingerprint=m.fingerprint AND "
            "t.occurrence=m.occurrence WHERE t.group_id=? AND t.model=? "
            "AND t.version='v1' AND t.status='completed'",
            (group, model),
        ).fetchall()
        for row in rows:
            record = dict(row)
            identifier = record.pop("translation_id")
            # Database IDs normally are UUID hex; validate before using in a path.
            if (
                not isinstance(identifier, str)
                or len(identifier) != 32
                or any(c not in "0123456789abcdef" for c in identifier)
            ):
                raise ValueError("Invalid translation identifier")
            record["original_text"] = record.pop("body")
            record["english_text"] = record.pop("translated_text")
            record["review_flags"] = json.loads(record.pop("flags"))
            record["source_reference"] = {
                "group_id": group,
                "fingerprint": record["fingerprint"],
                "occurrence": record["occurrence"],
            }
            payload = json.dumps(
                {
                    "schema_version": 1,
                    "record_type": "unreviewed_translation",
                    "translation_id": identifier,
                    **record,
                },
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8")
            target = destination / f"{identifier}.json"
            if target.exists() and target.read_bytes() == payload:
                continue
            fd, name = tempfile.mkstemp(dir=destination, suffix=".part")
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(name, target)
            finally:
                Path(name).unlink(missing_ok=True)
            exported += 1
    return exported


def translate_and_export(
    private: Path, translator: Translator, group: str, *, retry_failed: bool = False
) -> dict[str, int]:
    """Process up to 20 pending messages and export all completed cached results."""
    database = private / "state.sqlite3"
    counts = translate_pending(
        database,
        translator,
        group_id=group,
        approved_groups={group},
        retry_failed=retry_failed,
    )
    counts["files_saved"] = export_translations(
        database, private / "translated", group, translator.model
    )
    return counts
