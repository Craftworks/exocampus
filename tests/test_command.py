"""Tests of the `exocampus` command, run as a subprocess."""

import subprocess
import sys
from pathlib import Path

EXOCAMPUS = Path(sys.executable).with_name("exocampus")


def run_exocampus(*arguments: str) -> subprocess.CompletedProcess[str]:
    """Run the installed command without a terminal and capture its output."""
    return subprocess.run(
        [EXOCAMPUS, *arguments],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_help_describes_the_tool() -> None:
    result = run_exocampus("--help")

    assert result.returncode == 0
    assert "Extract claims from sources" in result.stdout
    assert result.stderr == ""
