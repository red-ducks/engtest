"""
Exercise lint discovery and reporting through the installed CLI.
"""

import json
import shutil
from pathlib import Path

from engtest import data
from integration.cli_support import run_engtest

FIXTURES = Path(__file__).parent / "data" / "lint"


def setup_project(root: Path) -> None:
    (root / "src" / "ignored").mkdir(parents=True)
    for name in ("pyproject.toml", "project_rules.py"):
        shutil.copy(FIXTURES / name, root)
    for name in ("subject.py", "second.py", "passing.py"):
        shutil.copy(FIXTURES / name, root / "src")
    shutil.copy(FIXTURES / "subject.py", root / "src" / "ignored")


def test_lint_reports_all_source_violations() -> None:
    """
    Report both violating files without importing them or walking exclusions.
    """
    root = data.tempdir()
    setup_project(root)

    result = run_engtest(root, "lint")

    assert result.returncode == 1, result.stderr
    assert "one_line src/second.py:1:1" in result.stdout
    assert "one_line src/subject.py:4:1" in result.stdout
    assert "assert length == 1" in result.stdout
    assert "Expected: 1" in result.stdout
    assert "Actual: 2" in result.stdout
    assert "ignored" not in result.stdout
    assert not result.stderr


def test_lint_accepts_explicit_target() -> None:
    """
    Restrict checking to the requested file and emit parseable JSON.
    """
    root = data.tempdir()
    setup_project(root)

    result = run_engtest(root, "lint", "--json", "src/passing.py")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"errors": [], "violations": []}


def test_lint_reports_errors_alongside_violations() -> None:
    """
    Report source and rule errors while retaining all other findings.
    """
    root = data.tempdir()
    setup_project(root)
    shutil.copy(FIXTURES / "invalid.py.txt", root / "src" / "invalid.py")
    shutil.copy(FIXTURES / "rule_error.py.txt", root / "src" / "rule_error.py")

    result = run_engtest(root, "lint", "--json")

    assert result.returncode == 2, result.stderr
    report = json.loads(result.stdout)
    assert len(report["errors"]) == 2
    assert report["errors"][0].startswith("src/invalid.py:2:")
    assert (
        report["errors"][1] == "src/rule_error.py:5:1: one_line (abort): SystemExit: 0"
    )
    assert [item["function"] for item in report["violations"]] == [
        "before",
        "after",
        "second",
        "first",
    ]
