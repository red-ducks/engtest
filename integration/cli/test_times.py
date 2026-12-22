"""
Inspect saved Test Case durations through the CLI.
"""

import os
import shutil
from pathlib import Path

from engtest import cli, data, param
from integration.cli_support import invoke_cli, run_engtest

FIXTURES = Path(__file__).parent / "data" / "times"


# --- Tests ---


@param(10)
@param(2, "--limit", "2")
@param(11, "--limit", "0")
def test_times_limits_saved_cases(count: int, *args: str) -> None:
    """
    Pass the requested limit to the saved report without truncating the total.
    """
    root = data.tempdir()
    run = root / ".engtest/runs/run-example"
    run.mkdir(parents=True)
    shutil.copy(FIXTURES / "run.json", run)
    rows = [
        "1.500 min  42.1%  test_a.py::test_slow",
        "1.000 min  28.0%  test_a.py::test_limit",
        "59.999 s  28.0%  test_a.py::test_middle",
        "1.000 s  0.5%  test_a.py::test_later",
        "1.000 s  0.5%  test_a.py::test_first",
        "999.999 ms  0.5%  test_a.py::test_small[0]",
        "999.999 ms  0.5%  test_a.py::test_small[1]",
        "0.000 ms  0.0%  test_b.py::test_fast[0]",
        "0.000 ms  0.0%  test_b.py::test_fast[1]",
        "0.000 ms  0.0%  test_b.py::test_fast[2]",
        "0.000 ms  0.0%  test_b.py::test_fast[3]",
    ]
    total = "Total 3.567 min across 11 tests"

    result = invoke_cli(root, "times", *args)

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.splitlines() == [*rows[:count], total]


def test_times_without_diagnostics() -> None:
    """
    Explain missing times without creating a run.
    """
    root = data.tempdir()

    result = invoke_cli(root, "times")

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout == "No test times available\n"
    assert not (root / ".engtest").exists()


def test_times_after_an_all_skipped_run_with_no_prior_timings() -> None:
    """
    Report unavailable times when there is no measured run to show.
    """
    root = data.tempdir()
    run = root / ".engtest/runs/run-skipped/run.json"
    run.parent.mkdir(parents=True)
    shutil.copy(FIXTURES / "skipped.json", run)

    result = invoke_cli(root, "times")

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout == "No test times available\n"


@param("empty.json")
@param("broken.json")
@param("invalid.json")
@param("incomplete-skip.json")
@param("targeted-skip.json")
def test_times_does_not_fall_back_to_older_results(filename: str) -> None:
    """
    Report unavailable times when the latest run is empty or invalid.
    """
    root = data.tempdir()
    older = root / ".engtest/runs/run-older/run.json"
    latest = root / ".engtest/runs/run-latest/run.json"
    older.parent.mkdir(parents=True)
    latest.parent.mkdir()
    shutil.copy(FIXTURES / "run.json", older)
    os.utime(older, (1, 1))
    shutil.copy(FIXTURES / filename, latest)

    result = invoke_cli(root, "times")

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout == "No test times available\n"


def test_times_command_usage() -> None:
    """
    Advertise the times report in the command overview.
    """
    root = data.tempdir()

    overview = invoke_cli(root, "--help")

    assert "engtest times" in " ".join(overview.stdout.split())
    assert not (root / ".engtest").exists()


def test_times_help() -> None:
    """
    Describe the ordering and limit options for saved times.
    """
    root = data.tempdir()

    help_text = invoke_cli(root, "times", "--help")

    assert help_text.returncode == 0, help_text.stderr
    assert "slowest to fastest" in " ".join(help_text.stdout.split())
    assert "--limit" in help_text.stdout
    assert "10" in help_text.stdout
    assert "0 for all" in help_text.stdout
    assert not (root / ".engtest").exists()


def test_times_escapes_ids_for_ascii_terminals() -> None:
    """
    Preserve identifiers when the terminal cannot display every character.
    """
    root = data.tempdir()
    run = root / ".engtest/runs/run-example"
    run.mkdir(parents=True)
    shutil.copy(FIXTURES / "unicode.json", run / "run.json")

    result = run_engtest(root, "times", env={**os.environ, "PYTHONIOENCODING": "ascii"})

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.splitlines() == [
        "250.000 ms  100.0%  test_caf\\xe9.py::test_value",
        "Total 250.000 ms across 1 test",
    ]


# --- Failures ---


def test_times_rejects_targets() -> None:
    """
    Reject unexpected targets without creating a run.
    """
    root = data.tempdir()

    extra = cli.invoke(cli.main, "times", "tests", cwd=root, prog="engtest")

    assert extra.exit_code == 2, extra.stderr + extra.stdout
    assert not (root / ".engtest").exists()


@param("0")
@param("2")
def test_times_reads_the_latest_target_without_rerunning_it(workers: str) -> None:
    """
    Show passing and failing rows from a real serial or parallel run.
    """
    root = data.tempdir()
    (root / "times").mkdir()
    shutil.copy(FIXTURES / "cases.py.txt", root / "times/test_cases.py")
    shutil.copy(FIXTURES / "cases.py.txt", root / "test_other.py")
    full = run_engtest(root, "--all", "-n", "0")
    assert full.returncode == 1, full.stderr + full.stdout
    assert "test_other.py" in full.stdout
    run = run_engtest(root, "-n", workers, "./times")
    assert run.returncode == 1, run.stderr + run.stdout
    saved = {path: path.read_bytes() for path in root.glob(".engtest/runs/*/run.json")}

    result = cli.invoke(cli.main, "times", cwd=root, prog="engtest")

    assert result.exit_code == 0, result.stderr + result.stdout
    assert result.stdout.splitlines()[-1].endswith("across 2 tests")
    assert sorted(line.split()[-1] for line in result.stdout.splitlines()[:-1]) == [
        "times/test_cases.py::test_value[0]",
        "times/test_cases.py::test_value[1]",
    ]
    assert len(saved) == 2
    assert {path: path.read_bytes() for path in root.glob(".engtest/runs/*/run.json")} == saved


@param("-1")
@param("1.5")
@param()
def test_times_requires_a_non_negative_integer(*values: str) -> None:
    """
    Reject missing, negative and non-integer limits as usage errors.
    """
    root = data.tempdir()

    result = invoke_cli(root, "times", "--limit", *values)

    assert result.returncode == 2, result.stderr + result.stdout
    assert "--limit" in result.stderr
    assert not (root / ".engtest").exists()
