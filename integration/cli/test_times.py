"""
Inspect saved Test Case durations through the installed command.
"""

import os
import shutil
from pathlib import Path

from engtest import data, param
from integration.cli_support import run_engtest

FIXTURES = Path(__file__).parent / "data" / "times"


def test_times_sorts_before_rounding_and_chooses_units_per_case() -> None:
    """
    Rank unrounded durations, breaking ties by Test ID across parameter rows.
    """
    root = data.tempdir()
    run = root / ".engtest/runs/run-example"
    run.mkdir(parents=True)
    shutil.copy(FIXTURES / "run.json", run)

    result = run_engtest(root, "times")

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.splitlines() == [
        "1.500 min  test_a.py::test_slow",
        "1.000 min  test_a.py::test_limit",
        "59.999 s  test_a.py::test_middle",
        "1.000 s  test_a.py::test_later",
        "1.000 s  test_a.py::test_first",
        "999.999 ms  test_a.py::test_small[0]",
        "999.999 ms  test_a.py::test_small[1]",
    ]


def test_times_without_diagnostics() -> None:
    """
    Explain missing times without creating a run.
    """
    root = data.tempdir()

    result = run_engtest(root, "times")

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

    result = run_engtest(root, "times")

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

    result = run_engtest(root, "times")

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout == "No test times available\n"


def test_times_command_usage() -> None:
    """
    Advertise the report and reject unexpected targets.
    """
    root = data.tempdir()

    overview = run_engtest(root, "--help")
    help_text = run_engtest(root, "times", "--help")
    extra = run_engtest(root, "times", "tests")

    assert "engtest times" in " ".join(overview.stdout.split())
    assert help_text.returncode == 0, help_text.stderr
    assert "slowest to fastest" in " ".join(help_text.stdout.split())
    assert extra.returncode == 2, extra.stderr + extra.stdout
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

    result = run_engtest(root, "times")

    assert result.returncode == 0, result.stderr + result.stdout
    assert sorted(line.split()[-1] for line in result.stdout.splitlines()) == [
        "times/test_cases.py::test_value[0]",
        "times/test_cases.py::test_value[1]",
    ]
    assert len(saved) == 2
    assert {path: path.read_bytes() for path in root.glob(".engtest/runs/*/run.json")} == saved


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
    assert result.stdout == "250.000 ms  test_caf\\xe9.py::test_value\n"
