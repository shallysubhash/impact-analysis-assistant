"""Display the limited demo reference, without loading WhatsApp data."""

import json
from dataclasses import asdict

from impact_framework import load_demo_framework


def main() -> None:
    """Print selected entries for local use by the demo and future agent tools."""
    print(
        json.dumps(
            {
                "scope": "Karnataka demo",
                "entries": [asdict(entry) for entry in load_demo_framework()],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
