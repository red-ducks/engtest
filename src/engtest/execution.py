"""
Run collected tests and record their outcomes.
"""

import collections.abc
import contextlib
import random
import tempfile
import time
import traceback
from typing import TextIO

from engtest.assertions import inspect_assertion
from engtest.discovery import TestCase
from engtest.events import CapturedOutput, TestResult

_CAPTURE_LIMIT = 2000


def run_tests(
    tests: collections.abc.Iterable[TestCase],
    seed: int,
    *,
    on_result: collections.abc.Callable[[TestResult], None] | None = None,
) -> list[TestResult]:
    """
    Run the tests in seeded order and return results in execution order.

    Sort by test ID before shuffling so a replay is independent of the input
    order of the cases.
    """
    ordered = sorted(tests, key=lambda test: test.id)
    random.Random(seed).shuffle(ordered)
    results = []
    for test in ordered:
        result = _run_test(test)
        results.append(result)
        if on_result is not None:
            on_result(result)
    return results


def _run_test(test: TestCase) -> TestResult:
    """
    Time one test call and capture exceptions, including SystemExit, as
    failures. Let KeyboardInterrupt propagate.
    """
    with (
        tempfile.TemporaryFile(
            mode="w+", encoding="utf-8", errors="backslashreplace"
        ) as stdout,
        tempfile.TemporaryFile(
            mode="w+", encoding="utf-8", errors="backslashreplace"
        ) as stderr,
    ):
        start = time.perf_counter()
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                test.function()
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - Record failures from test code.
            duration = time.perf_counter() - start
            failure = traceback.TracebackException.from_exception(exc)
            expression = values = None
            if type(exc) is AssertionError and failure.stack:
                # The optional inspection must preserve the original failure.
                with contextlib.suppress(Exception):
                    expression, values = inspect_assertion(exc, failure.stack[-1])
            return TestResult(
                test.id,
                duration,
                failure,
                values=values,
                stdout=_read_output(stdout),
                stderr=_read_output(stderr),
                expression=expression,
            )
        return TestResult(test.id, time.perf_counter() - start, None)


def _read_output(stream: TextIO) -> CapturedOutput | None:
    if stream.closed:
        return None
    stream.seek(0)
    text = stream.read(_CAPTURE_LIMIT + 1)
    return (
        CapturedOutput(text[:_CAPTURE_LIMIT], len(text) > _CAPTURE_LIMIT)
        if text
        else None
    )
