"""
Display saved Test Case durations in the terminal.
"""

import json
import math
import pathlib

from engtest.diagnostics import latest_manifest
from engtest.reporting import terminal_label


def report_saved_times(root: pathlib.Path) -> None:
    """
    List the latest run's Test Cases from slowest to fastest.
    """
    try:
        times = _saved_times(root)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        times = []
    if not times:
        print("No test times available")
        return

    for seconds, test_id in sorted(times, key=lambda item: (-item[0], item[1])):
        print(f"{_duration(seconds)}  {terminal_label(test_id)}")


def _saved_times(root: pathlib.Path) -> list[tuple[float, str]]:
    """
    Validate all timings before displaying any part of the run.
    """
    manifest = latest_manifest(root)
    if manifest is None:
        return []
    tests = json.loads(manifest.read_bytes())["tests"]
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
