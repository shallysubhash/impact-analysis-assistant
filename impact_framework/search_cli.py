"""Command line search for local report collections."""

import argparse
import json
from pathlib import Path

from impact_framework.search import (
    ReportQuery,
    load_reports,
    parse_period,
    search_reports,
)


def main() -> int:
    """Search reports locally; result JSON can contain private report text."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--place")
    parser.add_argument("--topic")
    parser.add_argument("--from-date", help="MM-DD; year remains unspecified")
    parser.add_argument("--to-date", help="MM-DD; year remains unspecified")
    args = parser.parse_args()
    try:
        start = parse_period(args.from_date) if args.from_date else None
        end = parse_period(args.to_date) if args.to_date else None
        results = search_reports(
            load_reports(args.reports), ReportQuery(args.place, args.topic, start, end)
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(json.dumps({"status": "failed", "category": type(error).__name__}))
        return 1
    print(
        json.dumps(
            {"count": len(results), "reports": results}, ensure_ascii=False, indent=2
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
