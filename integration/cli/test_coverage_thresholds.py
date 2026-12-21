"""
Enforce project coverage thresholds through the CLI.
"""

import shutil
from pathlib import Path

from engtest import data, param
from integration.cli_support import (
    FAILING_TEST,
    PASSING_TEST,
    invoke_cli,
    read_run,
    run_engtest,
    write,
)

FIXTURE = Path(__file__).parent / "data" / "coverage-thresholds"


# --- Helpers ---


def prepare_project(root: Path, replacement: str | None = None) -> None:
    """
    Install a production fixture with both executed and unimported source.
    """
    (root / "app").mkdir()
    for source in ("production.py", "unimported.py"):
        shutil.copy(FIXTURE / source, root / "app")
    if replacement is not None:
        write(root, "test_production.py", replacement)
        return
    shutil.copy(FIXTURE / "test_production.py.txt", root / "test_production.py")


def configure(root: Path, *settings: str, source: str = 'source = "app"') -> None:
    """
    Write coverage settings for the fixture's production source directory.
    """
    write(root, "pyproject.toml", "[tool.engtest.coverage]", source, *settings)


# --- Failures ---


@param("0", "83.33333333333333333333333333", "50", 0, "")
@param("2", "83.33333333333333333333333333", "50", 0, "")
@param("0", "83.33333333333333333333333334", "50", 1, "ERROR Line coverage (5/6)")
@param("2", "83.33333333333333333333333334", "50", 1, "ERROR Line coverage (5/6)")
@param("0", "80", "50.00000000000000000000000001", 1, "ERROR Branch coverage (1/2)")
@param("2", "80", "50.00000000000000000000000001", 1, "ERROR Branch coverage (1/2)")
def test_line_and_branch_minimums(workers: str, line: str, branch: str, code: int, prefix: str) -> None:
    """
    Count unimported statements and a missed exit independently and compare exactly.
    """
    root = data.tempdir()
    prepare_project(root)
    configure(root, f"min_line = {line}", f"min_branch = {branch}")

    result = run_engtest(root, "-n", workers)

    assert result.returncode == code, result.stderr + result.stdout
    assert bool(result.stderr) == bool(prefix), result.stderr
    assert result.stderr.startswith(prefix), result.stderr
    run = read_run(root)
    assert run["coverage"]["status"] == "complete"
    assert run["coverage"]["workers"] == int(workers)
    assert [test["status"] for test in run["tests"]] == ["passed", "passed"]


@param('min_line = "50"', "min_line")
@param("min_line = true", "min_line")
@param("min_line = -0.01", "min_line")
@param("min_branch = 100.01", "min_branch")
@param("min_branch = inf", "min_branch")
@param("min_branch = nan", "min_branch")
@param("min_branches = 50", "min_branches")
def test_invalid_threshold_stops_before_discovery(entry: str, setting: str) -> None:
    """
    Reject invalid or misspelled settings before creating run diagnostics.
    """
    root = data.tempdir()
    configure(root, entry)
    write(root, "test_example.py", PASSING_TEST)

    result = invoke_cli(root)

    assert result.returncode == 2, result.stderr + result.stdout
    assert setting in result.stderr, result.stderr
    assert not (root / ".engtest").exists()


@param("", "min_line = 0", 2, "coverage.source")
@param('source = "missing"', "min_line = 0", 2, "missing")
@param('source = "app"', "min_line = 0", 2, "no measurable line opportunities")
@param('source = "app"', "min_branch = 0", 2, "no measurable branch opportunities")
@param('source = "missing"', "", 0, "")
def test_scope_and_opt_in(source: str, minimum: str, code: int, message: str) -> None:
    """
    Require a usable scope only when a minimum is configured, including zero.
    """
    root = data.tempdir()
    write(root, "app/commented.py", "# Only a comment.")
    write(root, "test_example.py", PASSING_TEST)
    configure(root, minimum, source=source)

    result = run_engtest(root)

    assert result.returncode == code, result.stderr + result.stdout
    assert message in result.stderr, result.stderr


@param("min_branch = 0", 0, "")
@param("min_branch = 1", 1, "Branch coverage (0/2)")
@param("min_line = 1e-1000000000000000001", 1, "Line coverage (0/5)")
def test_minimums_count_wholly_unimported_source(setting: str, code: int, message: str) -> None:
    """
    Count reportable opportunities when no production lines or arcs were observed.
    """
    root = data.tempdir()
    (root / "app").mkdir()
    shutil.copy(FIXTURE / "production.py", root / "app")
    write(root, "test_example.py", PASSING_TEST)
    configure(root, setting)

    result = run_engtest(root)

    assert result.returncode == code, result.stderr + result.stdout
    assert message in result.stderr, result.stderr


@param("test_production.py::test_finish", None, 2, "run without a Target")
@param(None, FAILING_TEST, 1, "a successful run with Test Cases is required")
@param(None, "# No Test Cases.", 5, "a successful run with Test Cases is required")
def test_threshold_requires_a_successful_full_run(
    target: str | None, replacement: str | None, code: int, reason: str
) -> None:
    """
    Keep prior outcomes and reject coverage from a selected or unsuccessful run.
    """
    root = data.tempdir()
    prepare_project(root, replacement)
    configure(root, "min_line = 0")
    args = [target] if target else []

    result = run_engtest(root, *args)

    assert result.returncode == code, result.stderr + result.stdout
    assert f"Coverage thresholds could not be evaluated: {reason}" in result.stderr
    assert read_run(root)["target"] == target


@param("test_trace.py.txt", ["-n", "0"], "uncollected")
@param("test_worker_loss.py.txt", ["-n", "2", "--seed", "5"], "partial")
def test_gate_rejects_incomplete_observations(fixture: str, args: list[str], status: str) -> None:
    """
    Reject missing coverage from a lost serial tracer or an exited worker.
    """
    root = data.tempdir()
    (root / "app").mkdir()
    coverage_fixtures = FIXTURE.parent / "coverage"
    shutil.copy(coverage_fixtures / fixture, root / "test_incomplete.py")
    shutil.copy(coverage_fixtures / "subject.py", root)
    shutil.copy(FIXTURE / "production.py", root / "app")
    configure(root, "min_branch = 0")

    result = run_engtest(root, *args)

    assert result.returncode == 2, result.stderr + result.stdout
    assert "Coverage thresholds could not be evaluated" in result.stderr
    assert read_run(root)["coverage"]["status"] == status


def test_changed_unimported_source_prevents_evaluation() -> None:
    """
    Reject a changed denominator even when coverage observations are complete.
    """
    root = data.tempdir()
    prepare_project(root)
    shutil.copy(FIXTURE / "test_edit.py.txt", root / "test_edit.py")
    configure(root, "min_line = 0")

    result = run_engtest(root, "-n", "0")

    assert result.returncode == 2, result.stderr + result.stdout
    assert "production source scope changed during the run" in result.stderr
    assert read_run(root)["coverage"]["status"] == "complete"
