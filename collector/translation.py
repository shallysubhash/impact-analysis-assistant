"""Persist versioned translations alongside, never instead of, source messages."""

import argparse
import hashlib
import json
import logging
import re
import sqlite3
import time
import unicodedata
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from collector.drive_auth import PRIVATE, connect
from collector.translation_client import (
    MAX_CHARACTERS,
    TRANSLATION_SCOPE,
    GoogleTranslator,
    TranslationError,
)


class Translator(Protocol):
    model: str

    def translate(self, text: str) -> str: ...


def has_kannada(text: str) -> bool:
    """Detect Kannada letters, not language proficiency or Latin transliteration."""
    return any("\u0c80" <= c <= "\u0cff" and c.isalpha() for c in text)


def review_flags(source: str, translated: str) -> list[str]:
    """Conservative checks; these cannot prove semantic translation accuracy."""

    def numbers(text: str) -> Counter[str]:
        return Counter(
            "".join(str(unicodedata.decimal(c)) for c in token)
            for token in re.findall(r"\d+", text)
        )

    flags = ["human_review_required"]
    if numbers(source) != numbers(translated):
        flags.append("numbers_changed")
    if has_kannada(translated):
        flags.append("kannada_remains")
    return flags


def initialise_translations(connection: sqlite3.Connection) -> None:
    """Create an additive schema; captured records and earlier versions stay intact."""
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS translations (
          translation_id TEXT PRIMARY KEY, group_id TEXT NOT NULL,
          fingerprint TEXT NOT NULL, occurrence INTEGER NOT NULL,
          model TEXT NOT NULL, version TEXT NOT NULL, source_hash TEXT NOT NULL,
          source_language TEXT NOT NULL DEFAULT 'kn', target_language TEXT NOT NULL DEFAULT 'en',
          status TEXT NOT NULL DEFAULT 'pending', translated_text TEXT,
          flags TEXT NOT NULL DEFAULT '[]', review_status TEXT NOT NULL DEFAULT 'pending',
          attempts INTEGER NOT NULL DEFAULT 0, error TEXT, completed_at TEXT,
          upload_status TEXT NOT NULL DEFAULT 'pending',
          UNIQUE(group_id, fingerprint, occurrence, model, version));
        CREATE TABLE IF NOT EXISTS translation_upload_members (
          translation_id TEXT PRIMARY KEY, export_id TEXT NOT NULL);
    """)


def translate_pending(
    database: Path,
    translator: Translator,
    *,
    group_id: str,
    approved_groups: set[str],
    version: str = "v1",
    max_messages: int = 20,
    retry_failed: bool = False,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, int]:
    """Translate only explicit approved-group messages, caching successful versions."""
    from collector.upload import upload_lock

    if group_id not in approved_groups or not group_id:
        raise ValueError("Group is not approved")
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", version)
        or not 1 <= max_messages <= 100
    ):
        raise ValueError("Invalid version or message limit")
    if not database.is_file():
        raise FileNotFoundError("Import messages first")
    counts = {"completed": 0, "failed": 0, "not_applicable": 0, "remaining": 0}
    # Share the uploader lock to prevent concurrent translation/upload snapshots.
    with upload_lock(database):
        connection = sqlite3.connect(database, timeout=10)
        try:
            initialise_translations(connection)
            with connection:
                for fingerprint, occurrence, body in connection.execute(
                    "SELECT fingerprint, occurrence, body FROM messages WHERE group_id=?",
                    (group_id,),
                ).fetchall():
                    connection.execute(
                        "INSERT OR IGNORE INTO translations "
                        "(translation_id,group_id,fingerprint,occurrence,model,version,source_hash,status) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (
                            uuid.uuid4().hex,
                            group_id,
                            fingerprint,
                            occurrence,
                            translator.model,
                            version,
                            hashlib.sha256(body.encode()).hexdigest(),
                            "pending" if has_kannada(body) else "not_applicable",
                        ),
                    )
                if retry_failed:
                    connection.execute(
                        "UPDATE translations SET status='pending',error=NULL WHERE group_id=? AND model=? AND version=? AND status='failed'",
                        (group_id, translator.model, version),
                    )
            rows = connection.execute(
                "SELECT t.translation_id,m.body FROM translations t JOIN messages m "
                "ON m.group_id=t.group_id AND m.fingerprint=t.fingerprint AND m.occurrence=t.occurrence "
                "WHERE t.group_id=? AND t.model=? AND t.version=? AND t.status='pending' ORDER BY t.rowid LIMIT ?",
                (group_id, translator.model, version, max_messages),
            ).fetchall()
            for translation_id, body in rows:
                for attempt in range(3):
                    with connection:
                        connection.execute(
                            "UPDATE translations SET attempts=attempts+1 WHERE translation_id=?",
                            (translation_id,),
                        )
                    try:
                        if len(body) > MAX_CHARACTERS:
                            raise TranslationError("message_size_requires_review")
                        translated = translator.translate(body)
                        if not isinstance(translated, str) or not translated.strip():
                            raise TranslationError("invalid_translation_response", True)
                        with connection:
                            connection.execute(
                                "UPDATE translations SET status='completed',translated_text=?,flags=?,completed_at=?,error=NULL WHERE translation_id=?",
                                (
                                    translated,
                                    json.dumps(review_flags(body, translated)),
                                    datetime.now(UTC).isoformat(),
                                    translation_id,
                                ),
                            )
                        counts["completed"] += 1
                        break
                    except TranslationError as error:
                        terminal = not error.retryable or attempt == 2
                        with connection:
                            connection.execute(
                                "UPDATE translations SET status=?,error=? WHERE translation_id=?",
                                (
                                    "failed" if terminal else "pending",
                                    error.category,
                                    translation_id,
                                ),
                            )
                        if terminal:
                            counts["failed"] += 1
                            break
                        sleep(2**attempt)
                # Configuration/permission failures should not send more messages.
                if counts["failed"]:
                    break
            for status, count in connection.execute(
                "SELECT status,COUNT(*) FROM translations WHERE group_id=? AND model=? AND version=? GROUP BY status",
                (group_id, translator.model, version),
            ):
                if status == "pending":
                    counts["remaining"] = count
                elif status == "not_applicable":
                    counts["not_applicable"] = count
                elif status == "failed":
                    counts["failed"] = count
            return counts
        finally:
            connection.close()


def main() -> int:
    """Explicit cloud command; no background translation or secret output."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("connect")
    run = commands.add_parser("run")
    run.add_argument("--database", type=Path, default=PRIVATE / "state.sqlite3")
    run.add_argument("--project-id", required=True)
    run.add_argument("--group-id", required=True)
    run.add_argument("--approved-group", action="append", required=True)
    run.add_argument("--version", default="v1")
    run.add_argument("--max-messages", type=int, default=20)
    run.add_argument("--retry-failed", action="store_true")
    run.add_argument(
        "--allow-cloud",
        action="store_true",
        required=True,
        help="Acknowledge that selected message bodies are sent to Google Cloud Translation",
    )
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    translator = None
    try:
        if args.command == "connect":
            connect(
                PRIVATE / "google-oauth-client.json",
                PRIVATE / "translation-token.json",
                scopes=(TRANSLATION_SCOPE,),
            )
            print("Translation sign-in saved separately. No messages translated.")
            return 0
        translator = GoogleTranslator(
            args.project_id, PRIVATE / "translation-token.json"
        )
        result = translate_pending(
            args.database,
            translator,
            group_id=args.group_id,
            approved_groups=set(args.approved_group),
            version=args.version,
            max_messages=args.max_messages,
            retry_failed=args.retry_failed,
        )
        print(json.dumps(result))
        return 1 if result["failed"] else 0
    except Exception as error:
        category = (
            error.category
            if isinstance(error, TranslationError)
            else type(error).__name__
        )
        print(json.dumps({"status": "failed", "category": category}))
        return 1
    finally:
        if translator is not None:
            translator.close()


if __name__ == "__main__":
    raise SystemExit(main())
