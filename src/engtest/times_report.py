"""
Display saved Test Case durations in the terminal.
"""

import json
import math
import pathlib
import sys

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from engtest.diagnostics import run_manifests
from engtest.reporting import terminal_label, use_colour


def report_saved_times(root: pathlib.Path, *, limit: int | None = None) -> None:
    """
    Show the slowest ten measured Test Cases by default, or all cases for a zero limit.
    """
    try:
        times, earlier_run = _saved_times(root)
        total = math.fsum(seconds for seconds, _ in times)
    except (OSError, OverflowError):
        times = []
    if not times:
        print("No test times available")
        return

    if earlier_run is not None:
        source = terminal_label(earlier_run.relative_to(root).as_posix())
        print(f"Latest run skipped all Test Cases. Showing timings from {source}.")

    if limit is None:
        limit = 10
    ranked = sorted(times, key=lambda item: (-item[0], item[1]))
    rows = []
    for seconds, test_id in ranked[: limit or None]:
        share = seconds / total if total else 0
        rows.append((_duration(seconds), f"{share:.1%}", terminal_label(test_id)))
    noun = "test" if len(times) == 1 else "tests"
    _print_times(rows, f"Total {_duration(total)} across {len(times)} {noun}")


def _print_times(rows: list[tuple[str, str, str]], summary: str) -> None:
    """
    Show a Rich table in human terminals and one plain line per case elsewhere.
    """
    if not use_colour(sys.stdout):
        for row in rows:
            print("  ".join(row))
        print(summary)
        return

    console = Console(file=sys.stdout)
    if console.width < 40:
        for duration, percentage, test_id in rows:
            console.print(Text.assemble((duration, "bold cyan"), f"  {percentage}  {test_id}"), soft_wrap=True)
    else:
        console.print(_times_table(rows))
    console.print(Text(summary, style="bold"), soft_wrap=True)


def _times_table(rows: list[tuple[str, str, str]]) -> Table:
    """
    Keep numeric columns aligned while allowing long Test IDs to wrap.
    """
    table = Table(box=box.ROUNDED, header_style="bold cyan")
    table.add_column("Duration", justify="right", no_wrap=True)
    table.add_column("% of total", justify="right", no_wrap=True)
    table.add_column("Test ID", overflow="fold")
    for duration, percentage, test_id in rows:
        table.add_row(duration, percentage, Text(test_id))
    return table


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
        if not _valid_duration(seconds):
            return []
        times.append((seconds, test_id))
    return times


def _valid_duration(seconds: object) -> bool:
    """
    Reject booleans and require a finite, nonnegative duration.
    """
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return False
    return math.isfinite(seconds) and seconds >= 0


def _duration(seconds: float) -> str:
    """
    Choose the largest applicable unit before rounding.
    """
    if seconds >= 60:
        return f"{seconds / 60:.3f} min"
    if seconds >= 1:
        return f"{seconds:.3f} s"
    return f"{seconds * 1000:.3f} ms"
