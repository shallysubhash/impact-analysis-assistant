"""Import an operator-approved export; never display its private contents."""

import argparse
import json
import sqlite3
from dataclasses import asdict
from datetime import timedelta, timezone
from pathlib import Path

from collector.importer import import_export


def main() -> int:
    """Run a local import with explicit source and date interpretation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--database", type=Path, default=Path("private/state.sqlite3"))
    parser.add_argument("--group-id", required=True)
    parser.add_argument("--approved-group", action="append", required=True)
    parser.add_argument("--date-order", choices=["DMY", "MDY"], required=True)
    parser.add_argument("--utc-offset-minutes", type=int, required=True)
    arguments = parser.parse_args()
    try:
        result = import_export(
            arguments.source,
            arguments.database,
            group_id=arguments.group_id,
            approved_groups=set(arguments.approved_group),
            day_first=arguments.date_order == "DMY",
            source_zone=timezone(timedelta(minutes=arguments.utc_offset_minutes)),
        )
    except (OSError, ValueError, sqlite3.Error) as error:
        # Exception details can contain private paths or database values.
        print(json.dumps({"status": "failed", "category": type(error).__name__}))
        return 1
    print(json.dumps(asdict(result)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
