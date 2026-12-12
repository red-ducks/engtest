"""
Inspect saved timings without rerunning tests.
"""

import io
import os
import shutil
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engtest import data


def saved_run(filename: str = "run.json") -> Path:
    """
    Copy a measured run into a fresh project.
    """
    root = data.tempdir()
    saved = root / ".engtest/runs/run-example"
    saved.mkdir(parents=True)
    shutil.copy(Path(__file__).parent / "data/times" / filename, saved / "run.json")
    return root


def test_default_shows_ten_slowest_but_totals_all_cases() -> None:
    """
    Count the hidden case in the total and every percentage.
    """
    root = saved_run()
    stream = io.StringIO()
    from engtest.times_report import report_saved_times

    with redirect_stdout(stream):
        report_saved_times(root)
    lines = stream.getvalue().splitlines()

    assert len(lines) == 11
    assert lines[0] == "5.000 s  50.0%  test_a.py::test_slow[red]"
    assert lines[-2] == "500.000 ms  5.0%  test_a.py::test_rows[7]"
    assert lines[-1] == "Total 10.000 s across 11 tests"


def test_limit_changes_only_the_number_of_rows() -> None:
    """
    Request the slowest case or the complete list from the same saved run.
    """
    root = saved_run()
    first = io.StringIO()
    all_cases = io.StringIO()
    from engtest.times_report import report_saved_times

    with redirect_stdout(first):
        report_saved_times(root, limit=1)
    with redirect_stdout(all_cases):
        report_saved_times(root, limit=0)
    lines = all_cases.getvalue().splitlines()

    assert len(lines) == 12
    assert lines[-2] == "100.000 ms  1.0%  test_a.py::test_last"
    assert first.getvalue().splitlines() == [lines[0], lines[-1]]


def test_zero_total() -> None:
    """
    Report a zero share when no measurable time elapsed.
    """
    root = saved_run("zero.json")
    stream = io.StringIO()
    from engtest.times_report import report_saved_times

    with redirect_stdout(stream):
        report_saved_times(root)

    assert stream.getvalue().splitlines() == [
        "0.000 ms  0.0%  test_a.py::test_fast",
        "Total 0.000 ms across 1 test",
    ]


def terminal_times(root: Path, width: int, **environment: str) -> str:
    """
    Show the slowest case in a simulated interactive terminal.
    """
    from engtest.times_report import report_saved_times

    stream = io.StringIO()
    settings = {"TERM": "xterm-256color", "FORCE_COLOR": "1", "COLUMNS": str(width), **environment}

    with (
        patch.dict(os.environ, settings, clear=True),
        patch.object(stream, "isatty", return_value=True),
        redirect_stdout(stream),
    ):
        report_saved_times(root, limit=1)
    return stream.getvalue()


def test_human_terminal_shows_rich_table() -> None:
    """
    Keep parameter labels literal in the styled table.
    """
    root = saved_run()

    output = terminal_times(root, 100)

    assert "\x1b[" in output and "╭" in output
    assert "Duration" in output and "% of total" in output and "Test ID" in output
    assert "test_slow[red]" in output and "test_next" not in output
    assert "5.000 s" in output and "50.0%" in output
    assert "Total 10.000 s across 11 tests" in output.splitlines()[-1]


def test_overflowing_total_is_unavailable() -> None:
    """
    Treat a damaged report as unavailable before printing any timings.
    """
    root = saved_run("overflow.json")
    stream = io.StringIO()
    from engtest.times_report import report_saved_times

    with redirect_stdout(stream):
        report_saved_times(root)

    assert stream.getvalue() == "No test times available\n"


def test_narrow_terminal_preserves_values_and_ids() -> None:
    """
    Keep the full Test ID visible when the columns cannot fit.
    """
    root = saved_run()

    output = terminal_times(root, 20)

    assert "test_a.py::test_slow[red]" in output
    assert "5.000 s" in output and "50.0%" in output
    assert "Total 10.000 s across 11 tests" in output


def test_explicit_plain_output_in_terminal() -> None:
    """
    Honour the plain output setting even in a colour-capable terminal.
    """
    root = saved_run()

    output = terminal_times(root, 100, ENGTEST_OUTPUT="plain")

    assert output.splitlines() == [
        "5.000 s  50.0%  test_a.py::test_slow[red]",
        "Total 10.000 s across 11 tests",
    ]
