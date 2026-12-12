"""
Read saved coverage through the installed command.
"""

import io
import json
import os
import re
import shutil
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engtest import data, param
from engtest.coverage_report import report_saved_coverage
from integration.cli_support import FAILING_TEST, PASSING_TEST, run_engtest, write

FIXTURES = Path(__file__).parent / "data" / "coverage-thresholds"


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        """
        Simulate an interactive output stream.
        """
        return True


def terminal_coverage(root: Path, file: Path | None = None, /, **environment: str) -> str:
    """
    Observe coverage in a simulated terminal with forced colour.
    """
    stream = Terminal()
    settings = {
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
        "FORCE_COLOR": "1",
        "TTY_COMPATIBLE": "1",
        "COLUMNS": "80",
        **environment,
    }
    with patch.dict(os.environ, settings, clear=True), redirect_stdout(stream):
        report_saved_coverage(root, file)
    return stream.getvalue()


def coverage_percentages(output: str, filename: str) -> tuple[str, str]:
    """
    Extract the line and branch percentages for one row of the coverage table.
    """
    row = next(line for line in output.splitlines() if line.startswith(f"{filename}  "))
    _, lines, branches = row.rsplit(maxsplit=2)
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
    Keep saved line and branch percentages plain and unwrapped when redirected.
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
    env = dict(os.environ, FORCE_COLOR="1", TTY_COMPATIBLE="1", TERM="xterm-256color", COLUMNS="20")

    result = run_engtest(root, "coverage", env=env)
    manifests_after_summary = set(root.glob(".engtest/runs/*/run.json"))
    unobserved = run_engtest(root, "coverage", "app/unimported.py", env=env)

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.splitlines() == [
        "Saved coverage",
        "File  Line  Branch",
        "app/production.py  100.0%  50.0%",
        "test_production.py  100.0%  -",
    ]
    assert manifests_after_summary == manifests
    assert unobserved.returncode == 0, unobserved.stderr + unobserved.stdout
    assert unobserved.stdout == "No saved coverage for app/unimported.py\n"


def test_coverage_uses_the_latest_run_even_when_partial() -> None:
    """
    Label a failed Target run and show its files instead of an older full run's.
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
    assert "Partial run" in result.stdout and "Targeted run" in result.stdout
    assert "coverage/test_newer.py" in result.stdout
    assert "test_older.py" not in result.stdout
    assert source.returncode == 0, source.stderr
    assert "Partial run" in source.stdout and "Targeted run" in source.stdout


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
    env = dict(os.environ, FORCE_COLOR="1", TTY_COMPATIBLE="1", COLUMNS="20")

    result = run_engtest(root, "coverage", str(source), env=env)

    assert result.returncode == 0, result.stderr + result.stdout
    assert "\x1b" not in result.stdout
    assert "Saved coverage / app/production.py" in result.stdout
    lines = result.stdout.splitlines()
    definition = next(line for line in lines if "def finish(early):" in line)
    assert definition == "1  hit     def finish(early):"
    condition = next(line for line in lines if "if early:" in line)
    assert condition == "2  hit         if early:  [hit -> line 3, missed -> exit (line 1)]"
    assert set(root.glob(".engtest/runs/*/run.json")) == manifests


def test_coverage_displays_saved_branches_after_source_changes() -> None:
    """
    Keep the saved branch percentage when line coverage can no longer be calculated.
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
    assert coverage_percentages(result.stdout, "app/production.py") == ("-", "50.0%")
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


def legacy_project() -> Path:
    """
    Copy a saved line-only run into a fresh project.
    """
    root = data.tempdir()
    legacy = Path(__file__).parent / "data" / "coverage-report" / "legacy"
    saved = root / ".engtest" / "runs" / "run-legacy"
    shutil.copy(legacy / "source.py", root)
    saved.mkdir(parents=True)
    shutil.copy(legacy / "run.json", saved)
    shutil.copy(legacy / "coverage.json", saved)
    return root


def test_coverage_reads_line_only_runs() -> None:
    """
    Display the calculated line percentage from a version 1 artifact.
    """
    root = legacy_project()

    result = run_engtest(root, "coverage")
    source = run_engtest(root, "coverage", "./source.py")

    assert result.returncode == 0, result.stderr
    assert coverage_percentages(result.stdout, "source.py") == ("50.0%", "-")
    assert source.returncode == 0, source.stderr
    assert "Branch coverage unavailable" in source.stdout
    assert [line.split()[:2] for line in source.stdout.splitlines()[1:3]] == [
        ["1", "hit"],
        ["2", "missed"],
    ]


@param("CODEX_THREAD_ID")
@param("ENGTEST_OUTPUT")
def test_coverage_terminal_respects_plain_output(marker: str) -> None:
    """
    Keep both reports plain in a recognised agent or an explicitly plain terminal.
    """
    root = legacy_project()
    environment = {marker: "plain", "COLUMNS": "20"}

    summary = terminal_coverage(root, **environment)
    source = terminal_coverage(root, Path("source.py"), **environment)

    assert summary == "Saved coverage\nFile  Line  Branch\nsource.py  50.0%  -\n"
    assert source.splitlines() == [
        "Saved coverage / source.py",
        "1  hit     first = 1",
        "2  missed  second = 2",
        "Branch coverage unavailable",
    ]


def test_coverage_human_terminal_keeps_rich_output() -> None:
    """
    Keep the styled summary table and source in a human terminal.
    """
    root = legacy_project()

    summary = terminal_coverage(root)
    source = terminal_coverage(root, Path("source.py"))

    assert any(corner in summary for corner in ("╭", "┌"))
    assert "source.py" in summary
    assert re.search(r"\x1b\[33m *50\.0%\x1b\[0m", summary), summary
    assert "Saved coverage / source.py" in source
    assert "\x1b[32mhit" in source and "\x1b[31mmissed" in source
