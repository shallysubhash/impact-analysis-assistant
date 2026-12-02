"""Verify the configured tools accept valid code and catch known defects.

These are tooling smoke tests, not tests of the future WhatsApp integration.
All source samples are synthetic and all tool invocations are local.
"""

import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG = PROJECT_ROOT / "pyproject.toml"
VALID_SOURCE = 'def greeting(name: str) -> str:\n    return f"Hello, {name}"\n'


@pytest.mark.parametrize(
    ("arguments", "source", "expected_code", "diagnostic"),
    [
        (("ruff", "check"), VALID_SOURCE, 0, "All checks passed"),
        (("ruff", "format", "--check"), VALID_SOURCE, 0, "already formatted"),
        (("mypy",), VALID_SOURCE, 0, "Success"),
        (("ruff", "check"), "import os\n", 1, "F401"),
        (
            ("ruff", "format", "--check"),
            "def add(a:int,b:int)->int:\n return a+b\n",
            1,
            "would be reformatted",
        ),
        (
            ("mypy",),
            'def count() -> int:\n    return "three"\n',
            1,
            "return-value",
        ),
    ],
    ids=[
        "valid-lint",
        "valid-format",
        "valid-types",
        "unused-import",
        "format",
        "type",
    ],
)
def test_quality_gate(
    tmp_path: Path,
    arguments: tuple[str, ...],
    source: str,
    expected_code: int,
    diagnostic: str,
) -> None:
    """Exercise real tools against temporary files using our project settings."""
    sample = tmp_path / "sample.py"
    sample.write_text(source, encoding="utf-8")
    config_flag = "--config-file" if arguments[0] == "mypy" else "--config"
    result = subprocess.run(
        [sys.executable, "-m", *arguments, config_flag, str(CONFIG), str(sample)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    output = result.stdout + result.stderr
    assert result.returncode == expected_code, output
    assert diagnostic in output, output
