"""
Exercise the developer benchmark without recursively running engtest.
"""

import json
import subprocess
import sys

from engtest import data, expect_error, param
from scripts import benchmark

# --- Tests ---


def test_measure_command() -> None:
    """
    Count the command itself even with no descendants.
    """
    root = data.tempdir()

    metrics = benchmark.measure([sys.executable, "-c", "pass"], root, {})

    assert metrics["observed_processes"] == metrics["peak_processes"] == 1
    assert metrics["peak_rss_bytes"] >= 0
    assert metrics["wall_seconds"] > 0
    assert metrics["cpu_seconds"] >= 0


@param("fresh", "suite", 5, 0, False)
@param("unchanged", "selected", 0, 5, False)
@param("unchanged", "selected", 1, 4, True)
@param("unchanged", "selected", 0, 2, True)
@param("edit", "selected", 1, 4, False)
@param("edit", "selected", 0, 5, True)
@param("edit", "suite", 5, 0, True)
@param("full", "full", 9, 0, False)
def test_workload(scenario: str, mode: str, executed: int, skipped: int, unexpected: bool) -> None:
    """
    Preserve the actual counts and identify misleading scenarios.
    """
    path = data.tempdir() / "run.json"
    selection = {"mode": mode, "reason": "example", "skipped": skipped}
    manifest = {"tests": [{}] * executed, "selection": selection, "coverage": {"workers": 2}, "workers": "auto"}
    path.write_text(json.dumps(manifest))

    result = benchmark.workload({path}, scenario, 5)

    assert result == {
        "executed": executed,
        "skipped": skipped,
        "mode": mode,
        "reason": "example",
        "workers": "auto",
        "resolved_workers": 2,
        "unexpected": unexpected,
    }


def test_medians() -> None:
    """
    Keep slow fallbacks in each scenario's medians and preserve unavailable CPU time.
    """
    samples = [
        {"scenario": "edit", "unexpected": False, "metrics": {"wall_seconds": 1, "cpu_seconds": None}},
        {"scenario": "edit", "unexpected": True, "metrics": {"wall_seconds": 10, "cpu_seconds": None}},
        {"scenario": "edit", "unexpected": False, "metrics": {"wall_seconds": 3, "cpu_seconds": None}},
        {"scenario": "full", "unexpected": False, "metrics": {"wall_seconds": 12, "cpu_seconds": None}},
    ]

    result = benchmark.medians(samples)

    assert result == {
        "edit": {"wall_seconds": 3, "cpu_seconds": None},
        "full": {"wall_seconds": 12, "cpu_seconds": None},
    }


def test_table() -> None:
    """
    Display resource units and distinguish unavailable CPU time from zero.
    """
    metrics = {
        "wall_seconds": 1.25,
        "cpu_seconds": None,
        "peak_rss_bytes": 3145728,
        "observed_processes": 8,
        "peak_processes": 4,
    }

    table = benchmark.table({"fresh": metrics})

    assert "fresh" in table
    assert "1.25" in table
    assert "N/A" in table
    assert "MiB" in table
    assert "3.0" in table


# --- Failures ---


def test_failed_command() -> None:
    """
    Reject measurements from a failed invocation.
    """
    command = [sys.executable, "-c", "raise SystemExit(7)"]

    error = expect_error(subprocess.CalledProcessError, benchmark.measure, command, data.tempdir(), {})

    assert error.returncode == 7


def test_missing_diagnostics() -> None:
    """
    Never substitute a previous run when the command wrote no evidence.
    """
    error = expect_error(ValueError, benchmark.workload, set(), "fresh", 0)

    assert "fresh" in str(error)
    assert "run.json" in str(error)
