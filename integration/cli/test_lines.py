"""
Exercise line reports through the installed entry point.
"""

import shutil
from pathlib import Path

from engtest import cli, data
from integration.cli_support import ENGTEST


def test_lines() -> None:
    """
    Inspect a Test File without importing it or creating run diagnostics.
    """
    root = data.tempdir()
    shutil.copy(Path(__file__).parent / "data/lines/example.txt", root / "test_example.py")

    result = cli.run(ENGTEST, "lines", "test_example.py", cwd=root)

    assert result.exit_code == 0, result.stderr + result.stdout
    assert " ".join(result.stdout.splitlines()[-1].split()) == "1 1 0 0 0 test_example.py"
    assert not (root / ".engtest").exists()
