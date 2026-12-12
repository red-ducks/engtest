"""
Read saved coverage through the installed command.
"""

import json
import os
import re
import shutil
from pathlib import Path

from engtest import data, param
from integration.cli_support import FAILING_TEST, PASSING_TEST, run_engtest, write

FIXTURES = Path(__file__).parent / "data" / "coverage-thresholds"


def coverage_percentages(output: str, filename: str) -> tuple[str, str]:
    """
    Extract the line and branch percentages for one row of the coverage table.
    """
    row = next(line for line in output.splitlines() if filename in line)
    _, _, _, lines, _, branches, _ = row.split()
    return lines, branches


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
    Show separate plain and coloured percentages from a saved serial or parallel run.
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
    plain_env = dict(os.environ, FORCE_COLOR="", TTY_COMPATIBLE="0")
    colour_env = dict(plain_env, FORCE_COLOR="1", TTY_COMPATIBLE="1", TERM="xterm-256color", COLORTERM="truecolor")
    colour_env.pop("NO_COLOR", None)

    result = run_engtest(root, "coverage", env=plain_env)
    coloured = run_engtest(root, "coverage", env=colour_env)
    manifests_after_summary = set(root.glob(".engtest/runs/*/run.json"))
    unobserved = run_engtest(root, "coverage", "app/unimported.py", env=plain_env)
    coloured_row = next((row for row in coloured.stdout.splitlines() if "app/production.py" in row), "")

    assert result.returncode == 0, result.stderr
    assert "Line" in result.stdout and "Branch" in result.stdout
    assert coverage_percentages(result.stdout, "app/production.py") == (
        "100.0%",
        "50.0%",
    )
    assert coloured.returncode == 0, coloured.stderr + coloured.stdout
    # Rich uses native console capabilities to choose a colour mode on Windows.
    if os.name != "nt":
        assert re.search(r"\x1b\[38;2;0;138;0m *100\.0%\x1b\[0m", coloured_row), coloured.stdout
        assert re.search(r"\x1b\[33m *50\.0%\x1b\[0m", coloured_row), coloured.stdout
    assert "unimported.py" not in result.stdout
    assert manifests_after_summary == manifests
    assert unobserved.returncode == 0, unobserved.stderr
    assert unobserved.stdout.strip() == "No saved coverage for app/unimported.py"


def test_coverage_retains_cases_across_a_failed_target() -> None:
    """
    Mark the snapshot incomplete and preserve valid cases outside a failed Target.
    """
    root = data.tempdir()
    write(root, "test_older.py", PASSING_TEST)
    older = run_engtest(root, "--all")
    assert older.returncode == 0, older.stderr + older.stdout
    write(root, "coverage/test_newer.py", FAILING_TEST)
    newer = run_engtest(root, "./coverage")
    assert newer.returncode == 1, newer.stderr + newer.stdout
    (root / ".engtest/runs/run-unpublished/run.json").mkdir(parents=True)

    result = run_engtest(root, "coverage")
    source = run_engtest(root, "coverage", "coverage/test_newer.py")

    assert result.returncode == 0, result.stderr
    assert "Incomplete" in result.stdout
    assert "coverage/test_newer.py" in result.stdout
    assert coverage_percentages(result.stdout, "test_older.py") == ("100.0%", "-")
    assert source.returncode == 0, source.stderr
    assert "Incomplete" in source.stdout


@param("0")
@param("2")
def test_coverage_shows_saved_source_and_branch_exits(workers: str) -> None:
    """
    Show the taken return and untaken function exit on a covered line.
    """
    root = data.tempdir()
    app = root / "app"
    app.mkdir()
    source = app / "production.py"
    shutil.copy(FIXTURES / "production.py", source)
    shutil.copy(FIXTURES / "test_production.py.txt", root / "test_production.py")
    run = run_engtest(root, "-n", workers)
    assert run.returncode == 0, run.stderr + run.stdout
    manifests = set(root.glob(".engtest/runs/*/run.json"))

    result = run_engtest(root, "coverage", str(source))

    assert result.returncode == 0, result.stderr
    assert "Saved coverage / app/production.py" in result.stdout
    lines = result.stdout.splitlines()
    definition = next(line for line in lines if "def finish(early):" in line)
    assert definition.split()[:2] == ["1", "hit"]
    condition = next(line for line in lines if "if early:" in line)
    assert condition.split()[:2] == ["2", "hit"]
    assert "hit -> line 3" in condition
    assert "missed -> exit (line 1)" in condition
    assert set(root.glob(".engtest/runs/*/run.json")) == manifests


def test_coverage_rejects_saved_branches_after_source_changes() -> None:
    """
    Reject both percentages when the source changes before another run.
    """
    root = data.tempdir()
    app = root / "app"
    app.mkdir()
    shutil.copy(FIXTURES / "production.py", app)
    shutil.copy(FIXTURES / "test_production.py.txt", root / "test_production.py")
    run = run_engtest(root, "-n", "0")
    assert run.returncode == 0, run.stderr + run.stdout
    write(root, "app/production.py", "# Source changed after the run.")

    result = run_engtest(root, "coverage")
    source = run_engtest(root, "coverage", "app/production.py")

    assert result.returncode == 0, result.stderr
    assert coverage_percentages(result.stdout, "app/production.py") == ("-", "-")
    assert "Stale" in result.stdout
    assert source.returncode == 0, source.stderr
    assert source.stdout.strip() == "Source differs from the saved run: app/production.py"


@param(("observed_arcs", "observed_branches"), False)
@param(("observed_branches",), False)
@param((), True)
def test_coverage_reports_incomplete_branch_attribution(
    remove_owner_from: tuple[str, ...], empty_raw_arcs: bool
) -> None:
    """
    Show line coverage when a saved file cannot attribute its branch exits.
    """
    root = data.tempdir()
    app = root / "app"
    app.mkdir()
    shutil.copy(FIXTURES / "production.py", app)
    shutil.copy(FIXTURES / "test_production.py.txt", root / "test_production.py")
    setup = run_engtest(root, "-n", "0")
    assert setup.returncode == 0, setup.stderr + setup.stdout
    (root / ".engtest/coverage-snapshot.json").unlink()
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    payload = json.loads(artifact.read_bytes())
    file = payload["shards"][0]["files"]["app/production.py"]
    owner = next(iter(file["contexts"]))
    for field in remove_owner_from:
        del file[field][owner]
    if empty_raw_arcs:
        file["observed_arcs"][owner] = []
    artifact.write_text(json.dumps(payload), encoding="utf-8")

    report = run_engtest(root, "coverage")

    assert report.returncode == 0, report.stderr
    assert coverage_percentages(report.stdout, "app/production.py") == ("100.0%", "-")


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
    source = run_engtest(root, "coverage", "./source.py")

    assert result.returncode == 0, result.stderr
    assert "Legacy run" in result.stdout
    assert coverage_percentages(result.stdout, "source.py") == ("50.0%", "-")
    assert source.returncode == 0, source.stderr
    assert "Branch coverage unavailable" in source.stdout
    assert [line.split()[:2] for line in source.stdout.splitlines()[1:3]] == [
        ["1", "hit"],
        ["2", "missed"],
    ]


def test_rerun_replaces_lines_and_branches_without_losing_skipped_hits() -> None:
    """
    Replace one case across workers even when the source bytes are unchanged.
    """
    root = data.tempdir()
    shutil.copy(FIXTURES / "production.py", root)
    test = root / "test_replace.py"
    shutil.copy(FIXTURES.parent / "coverage/test_replace.py.txt", test)
    first = run_engtest(root, "--all", "-n", "2", env=dict(os.environ, TAKE_EARLY_EXIT="yes"))
    assert first.returncode == 0, first.stderr + first.stdout
    env = os.environ.copy()
    env.pop("TAKE_EARLY_EXIT", None)

    rerun = run_engtest(root, "test_replace.py::test_path", "-n", "0", env=env)
    report = run_engtest(root, "coverage")
    source = run_engtest(root, "coverage", "production.py")
    test.rename(root / "test_renamed.py")
    renamed = run_engtest(root, "coverage")

    assert rerun.returncode == 0, rerun.stderr + rerun.stdout
    assert coverage_percentages(report.stdout, "production.py") == ("80.0%", "50.0%")
    assert "missed -> line 3" in source.stdout
    assert "hit -> exit" in source.stdout
    assert "Stale" in renamed.stdout
    assert "production.py" not in renamed.stdout


def test_target_cannot_credit_source_edited_during_execution() -> None:
    """
    Reject hits recorded before the target replaced its own dependency.
    """
    root = data.tempdir()
    fixtures = FIXTURES.parent / "coverage"
    shutil.copy(fixtures / "subject.py", root)
    shutil.copy(fixtures / "test_changed.py.txt", root / "test_changed.py")

    result = run_engtest(root, "-n", "0", "test_changed.py")
    report = run_engtest(root, "coverage")

    assert result.returncode == 0, result.stderr + result.stdout
    assert "Incomplete" in report.stdout
    assert "subject.py" not in report.stdout
