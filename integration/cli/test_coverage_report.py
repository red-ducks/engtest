"""
Read saved coverage through the installed command.
"""

import shutil
from pathlib import Path

from engtest import data, param
from integration.cli_support import FAILING_TEST, PASSING_TEST, run_engtest, write

FIXTURES = Path(__file__).parent / "data" / "coverage-thresholds"


def test_coverage_without_a_saved_run() -> None:
    """
    Explain that no coverage is available in a new project.
    """
    root = data.tempdir()

    result = run_engtest(root, "coverage")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "No coverage stats available"
    assert not (root / ".engtest").exists()


@param("0")
@param("2")
def test_coverage_reports_saved_line_and_branch_percentages(workers: str) -> None:
    """
    Show separate percentages from a saved serial or parallel run.
    """
    root = data.tempdir()
    app = root / "app"
    app.mkdir()
    shutil.copy(FIXTURES / "production.py", app)
    shutil.copy(FIXTURES / "unimported.py", app)
    shutil.copy(FIXTURES / "test_production.py.txt", root / "test_production.py")
    run = run_engtest(root, "-n", workers)
    assert run.returncode == 0, run.stderr
    manifests = set(root.glob(".engtest/runs/*/run.json"))

    result = run_engtest(root, "coverage")

    assert result.returncode == 0, result.stderr
    assert "Line" in result.stdout and "Branch" in result.stdout
    production = next(
        line for line in result.stdout.splitlines() if "app/production.py" in line
    )
    assert "100.0%" in production and "50.0%" in production, production
    assert "unimported.py" not in result.stdout
    assert set(root.glob(".engtest/runs/*/run.json")) == manifests


def test_coverage_uses_the_latest_run_even_when_partial() -> None:
    """
    Label a failed Target run and show its files instead of an older full run's.
    """
    root = data.tempdir()
    write(root, "test_older.py", PASSING_TEST)
    assert run_engtest(root, "--all").returncode == 0
    write(root, "coverage/test_newer.py", FAILING_TEST)
    assert run_engtest(root, "./coverage").returncode == 1

    result = run_engtest(root, "coverage")

    assert result.returncode == 0, result.stderr
    assert "Partial run" in result.stdout and "Targeted run" in result.stdout
    assert "coverage/test_newer.py" in result.stdout
    assert "test_older.py" not in result.stdout


def test_coverage_displays_saved_branches_after_source_changes() -> None:
    """
    Keep the saved branch percentage when line coverage can no longer be calculated.
    """
    root = data.tempdir()
    app = root / "app"
    app.mkdir()
    shutil.copy(FIXTURES / "production.py", app)
    shutil.copy(FIXTURES / "test_production.py.txt", root / "test_production.py")
    assert run_engtest(root, "-n", "0").returncode == 0
    write(root, "app/production.py", "# Source changed after the run.")

    result = run_engtest(root, "coverage")

    assert result.returncode == 0, result.stderr
    production = next(
        line for line in result.stdout.splitlines() if "app/production.py" in line
    )
    assert "-" in production and "50.0%" in production, production
    assert "100.0%" not in production


def test_coverage_reads_line_only_runs() -> None:
    """
    Display the calculated line percentage from a version 1 artifact.
    """
    root = data.tempdir()
    legacy = Path(__file__).parent / "data" / "coverage-report" / "legacy"
    saved = root / ".engtest" / "runs" / "run-legacy"
    shutil.copy(legacy / "source.py", root)
    saved.mkdir(parents=True)
    shutil.copy(legacy / "run.json", saved)
    shutil.copy(legacy / "coverage.json", saved)

    result = run_engtest(root, "coverage")

    assert result.returncode == 0, result.stderr
    source = next(line for line in result.stdout.splitlines() if "source.py" in line)
    assert "50.0%" in source and "-" in source, source
