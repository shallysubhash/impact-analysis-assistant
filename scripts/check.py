"""Run local Python quality gates without changing source files."""

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    """Run every gate and return a failure if any gate fails."""
    checks = (
        ("Lint", "ruff", "check", "."),
        ("Formatting", "ruff", "format", "--check", "."),
        ("Types", "mypy"),
        ("Tests", "pytest"),
    )
    failed = []
    for name, module, *arguments in checks:
        print(f"\n{name}", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", module, *arguments],
            cwd=PROJECT_ROOT,
            check=False,
        )
        if result.returncode:
            failed.append(name)

    if failed:
        print(f"\nFailed checks: {', '.join(failed)}", flush=True)
        return 1
    print("\nAll Python checks passed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
