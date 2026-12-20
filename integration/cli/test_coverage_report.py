"""
Read saved coverage through the CLI.
"""

import os
import shutil
from pathlib import Path

from engtest import data
from integration.cli_support import invoke_cli, run_engtest

FIXTURES = Path(__file__).parent / "data" / "coverage-thresholds"


# --- Helpers ---


def _saved_coverage() -> tuple[Path, set[Path], dict[str, str]]:
    """
    Record parallel coverage and configure a narrow terminal with forced color.
    """
    root = data.tempdir()
    app = root / "app"
    app.mkdir()
    shutil.copy(FIXTURES / "production.py", app)
    shutil.copy(FIXTURES / "unimported.py", app)
    shutil.copy(FIXTURES / "test_production.py.txt", root / "test_production.py")
    run = run_engtest(root, "-n", "2")
    assert run.returncode == 0, run.stderr
    manifests = set(root.glob(".engtest/runs/*/run.json"))
    env = dict(os.environ, FORCE_COLOR="1", TTY_COMPATIBLE="1", TERM="xterm-256color", COLUMNS="20")
    return root, manifests, env


# --- Tests ---


def test_coverage_reports_saved_line_and_branch_percentages() -> None:
    """
    Keep saved line and branch percentages plain and unwrapped when redirected.
    """
    root, manifests, env = _saved_coverage()

    result = run_engtest(root, "coverage", env=env)

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.splitlines() == [
        "Saved coverage",
        "File  Line  Branch",
        "app/production.py  100.0%  50.0%",
        "test_production.py  100.0%  -",
    ]
    assert set(root.glob(".engtest/runs/*/run.json")) == manifests


def test_coverage_reports_unobserved_source() -> None:
    """
    Explain missing coverage for unimported files.
    """
    root, manifests, env = _saved_coverage()

    unobserved = run_engtest(root, "coverage", "app/unimported.py", env=env)

    assert unobserved.returncode == 0, unobserved.stderr + unobserved.stdout
    assert unobserved.stdout == "No saved coverage for app/unimported.py\n"
    assert set(root.glob(".engtest/runs/*/run.json")) == manifests


def test_coverage_reports_saved_branches() -> None:
    """
    Keep branch destinations plain and unwrapped for an absolute file target.
    """
    root, manifests, env = _saved_coverage()

    source = run_engtest(root, "coverage", str(root / "app/production.py"), env=env)

    assert source.returncode == 0, source.stderr + source.stdout
    assert "\x1b" not in source.stdout
    assert "Saved coverage / app/production.py" in source.stdout
    assert "1  hit     def finish(early):" in source.stdout.splitlines()
    assert "2  hit         if early:  [hit -> line 3, missed -> exit (line 1)]" in source.stdout.splitlines()
    assert set(root.glob(".engtest/runs/*/run.json")) == manifests


def test_coverage_filters_saved_tests() -> None:
    """
    Attribute only matching test hits in the saved report.
    """
    root, manifests, _ = _saved_coverage()

    selected = invoke_cli(root, "coverage", "test_production.py", "--test", "test_production.py::test_fin*")

    assert selected.returncode == 0, selected.stderr + selected.stdout
    assert "missed  def test_finish" in selected.stdout
    assert "hit         assert finish(True)" in selected.stdout
    assert "missed      assert extra()" in selected.stdout
    assert set(root.glob(".engtest/runs/*/run.json")) == manifests


# --- Failures ---


def test_target_cannot_credit_source_edited_during_execution() -> None:
    """
    Reject hits recorded before the target replaced its own dependency.
    """
    root = data.tempdir()
    fixtures = FIXTURES.parent / "coverage"
    shutil.copy(fixtures / "subject.py", root)
    shutil.copy(fixtures / "test_changed.py.txt", root / "test_changed.py")
    result = run_engtest(root, "-n", "0", "test_changed.py")

    report = invoke_cli(root, "coverage")

    assert result.returncode == 0, result.stderr + result.stdout
    assert "Incomplete" in report.stdout
    assert "subject.py" not in report.stdout
