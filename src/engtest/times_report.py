"""
Display saved Test Case durations in the terminal.
"""

import json
import math
import pathlib

from engtest.diagnostics import run_manifests
from engtest.reporting import terminal_label


def report_saved_times(root: pathlib.Path) -> None:
    """
    List measured Test Cases from slowest to fastest.
    """
    try:
        times, earlier_run = _saved_times(root)
    except OSError:
        times, earlier_run = [], None
    if not times:
        print("No test times available")
        return

    if earlier_run is not None:
        source = terminal_label(earlier_run.relative_to(root).as_posix())
        print(f"Latest run skipped all Test Cases. Showing timings from {source}.")
    for seconds, test_id in sorted(times, key=lambda item: (-item[0], item[1])):
        print(f"{_duration(seconds)}  {terminal_label(test_id)}")


def _saved_times(root: pathlib.Path) -> tuple[list[tuple[float, str]], pathlib.Path | None]:
    """
    Use the newest measured run when the latest run skipped all Test Cases.
    """
    manifests = sorted(run_manifests(root), reverse=True)
    if not manifests:
        return [], None

    _, latest = manifests[0]
    times, all_skipped = _manifest_times(latest)
    if not all_skipped:
        return times, None

    for _, earlier in manifests[1:]:
        times, _ = _manifest_times(earlier)
        if times:
            return times, earlier
    return [], None


def _manifest_times(manifest: pathlib.Path) -> tuple[list[tuple[float, str]], bool]:
    """
    Read valid timings and distinguish a documented no-op from missing results.
    """
    try:
        run = json.loads(manifest.read_bytes())
        tests = run["tests"]
        if tests == [] and run.get("discovery_errors") == [] and run["target"] is None:
            return [], _all_skipped(run.get("selection"))
        return _test_times(tests), False
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return [], False


def _all_skipped(selection: object) -> bool:
    """
    Recognize automatic selection of zero cases from a non-empty suite.
    """
    if not isinstance(selection, dict) or selection.get("mode") != "selected" or selection.get("included") != {}:
        return False
    skipped = selection.get("skipped")
    return type(skipped) is int and skipped > 0


def _test_times(tests: object) -> list[tuple[float, str]]:
    """
    Validate all timings before displaying any part of the run.
    """
    if not isinstance(tests, list):
        return []

    times = []
    for case in tests:
        test_id = case["id"]
        seconds = case["duration"]
        if not isinstance(test_id, str) or not test_id:
            return []
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
            return []
        if not math.isfinite(seconds) or seconds < 0:
            return []
        times.append((seconds, test_id))
    return times


def _duration(seconds: float) -> str:
    """
    Choose the largest applicable unit before rounding.
    """
    if seconds >= 60:
        return f"{seconds / 60:.3f} min"
    if seconds >= 1:
        return f"{seconds:.3f} s"
    return f"{seconds * 1000:.3f} ms"
