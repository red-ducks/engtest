"""
Render test outcomes and discovery errors for the terminal.
"""

import sys

from engtest.discovery import DiscoveryError
from engtest.execution import TestResult


def report(
    results: list[TestResult],
    errors: list[DiscoveryError],
    duration: float,
    target: str | None,
) -> None:
    """
    Print test results and total elapsed time to stdout, and discovery errors
    to stderr. Use the target to identify an empty selection in the report.
    """
    for error in errors:
        print(f"ERROR {error.path}: {error.message}", file=sys.stderr)
        if error.traceback is not None:
            print("".join(error.traceback.format()), end="", file=sys.stderr)

    failed = 0
    for result in results:
        if result.failure is None:
            print(f"PASS {result.id} ({result.duration:.3f}s)")
        else:
            failed += 1
            print(f"FAIL {result.id} ({result.duration:.3f}s)")
            print("".join(result.failure.format()), end="")

    if not results and not errors:
        print(f"No tests found for {target}" if target else "No tests found")

    passed = len(results) - failed
    print(
        f"{passed} passed, {failed} failed, {len(errors)} discovery errors in {duration:.3f}s"
    )
