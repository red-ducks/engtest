"""
Run collected tests and record their outcomes.
"""

import collections.abc
import dataclasses
import random
import time
import traceback

from engtest.discovery import TestCase


@dataclasses.dataclass(frozen=True)
class TestResult:
    """
    The test ID, elapsed time in seconds, and optional failure traceback.
    """

    id: str
    duration: float
    failure: traceback.TracebackException | None


def run_tests(tests: collections.abc.Iterable[TestCase], seed: int) -> list[TestResult]:
    """
    Run the tests in seeded order and return results in execution order.

    Sort by test ID before shuffling so a replay is independent of the input
    order of the cases.
    """
    ordered = sorted(tests, key=lambda test: test.id)
    random.Random(seed).shuffle(ordered)
    return [_run_test(test) for test in ordered]


def _run_test(test: TestCase) -> TestResult:
    """
    Time one test call and capture exceptions, including SystemExit, as
    failures. Let KeyboardInterrupt propagate.
    """
    start = time.perf_counter()
    try:
        test.function()
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - Record failures from test code.
        duration = time.perf_counter() - start
        return TestResult(
            test.id, duration, traceback.TracebackException.from_exception(exc)
        )
    return TestResult(test.id, time.perf_counter() - start, None)
