"""
Exercise lint discovery and reporting through the installed CLI.
"""

import json
import shutil
from pathlib import Path

from engtest import data
from integration.cli_support import run_engtest, temporary_project


def test_lint_rejects_split_if_headers() -> None:
    """
    Report the keyword for split headers and allow multiline bodies.
    """
    test_dir = Path(__file__).resolve().parent
    fixture = test_dir / "data/if-headers/subject.py.txt"
    repo = test_dir.parents[1]

    with temporary_project() as root:
        shutil.copyfile(repo / "pyproject.toml", root / "pyproject.toml")
        for name in ("lint", "src", "tests", "integration/cli/data"):
            (root / name).mkdir(parents=True)
        for name in ("__init__.py", "rules.py"):
            shutil.copyfile(repo / "lint" / name, root / "lint" / name)
        shutil.copyfile(fixture, root / "src/subject.py")
        shutil.copyfile(fixture, root / "integration/cli/data/excluded.py")

        result = run_engtest(root, "lint", "--json")

    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["errors"] == []
    assert {entry["path"] for entry in report["violations"]} == {"src/subject.py"}
    findings = [(entry["rule_name"], entry["line"], entry["column"]) for entry in report["violations"]]
    assert findings == [
        ("single_line_if_header", 1, 1),
        ("single_line_if_header", 9, 1),
        ("single_line_if_header", 15, 9),
    ]


def test_lint_reports_all_source_violations() -> None:
    """
    Report both violating files without importing them or walking exclusions.
    """
    root = data.tempdir("projects/lint")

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
    root = data.tempdir("projects/lint")

    result = run_engtest(root, "lint", "--json", "src/passing.py")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"errors": [], "violations": []}


def test_lint_reports_errors_alongside_violations() -> None:
    """
    Report source and rule errors while retaining all other findings.
    """
    root = data.tempdir("projects/lint")
    (root / "src/invalid.py.txt").rename(root / "src/invalid.py")
    (root / "src/rule_error.py.txt").rename(root / "src/rule_error.py")

    result = run_engtest(root, "lint", "--json")

    assert result.returncode == 2, result.stderr
    report = json.loads(result.stdout)
    assert len(report["errors"]) == 2
    assert report["errors"][0].startswith("src/invalid.py:2:")
    assert report["errors"][1] == "src/rule_error.py:5:1: one_line (abort): SystemExit: 0"
    assert [item["function"] for item in report["violations"]] == [
        "before",
        "after",
        "second",
        "first",
    ]
