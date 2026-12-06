"""
Exercise the terminal reporter with results delivered by concurrent callers.
"""

import concurrent.futures
import io
import pathlib
import traceback

from engtest.events import RunFinished, RunStarted, TestResult
from engtest.reporting import TerminalReporter


def test_reporter_accepts_concurrent_results_in_any_order() -> None:
    """
    Arrival order does not affect the final overview or diagnostic order.
    """
    failure = traceback.TracebackException.from_exception(ValueError("wrong value"))
    results = [
        TestResult(f"tests/test_{index}.py::test_result", 0.001, None)
        for index in range(80)
    ]
    results.extend(
        (
            TestResult("tests/test_b.py::test_b", 0.002, failure),
            TestResult("tests/test_a.py::test_a", 0.003, failure),
        )
    )
    started = RunStarted(tuple(result.id for result in results), seed=123, workers=8)
    serial, parallel = io.StringIO(), io.StringIO()
    with TerminalReporter(serial, pathlib.Path.cwd()) as reporter:
        reporter.consume(started)
        for result in results:
            reporter.consume(result)
        reporter.consume(RunFinished(0.1))
    with TerminalReporter(parallel, pathlib.Path.cwd()) as reporter:
        reporter.consume(started)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as workers:
            list(workers.map(reporter.consume, reversed(results)))
        reporter.consume(RunFinished(0.1))

    output = parallel.getvalue()
    assert output == serial.getvalue()
    assert "2 failed · 80 passed" in output
    assert output.index("× test_a") < output.index("× test_b")
