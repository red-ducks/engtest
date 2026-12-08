"""
Run collected tests and record their outcomes.
"""

import collections.abc
import dataclasses
import inspect
import pathlib
import random
import time

from engtest._resources import Test
from engtest._testdata import record_data_file, test_data_context
from engtest.capture import CapturedOutput, capture_output
from engtest.configuration import WorkerCount
from engtest.discovery import DiscoveryError, TestCase
from engtest.failures import (
    AssertionDetails,
    Failure,
    describe_assertion,
    find_call_site,
    snapshot_exception,
)


@dataclasses.dataclass(frozen=True)
class TestResult:
    """
    The test ID, elapsed time in seconds, and optional failure traceback.
    """

    id: str
    duration: float
    failure: Failure | None
    output: CapturedOutput = dataclasses.field(default_factory=CapturedOutput)
    assertion: AssertionDetails | None = None
    call_site: tuple[str, int] | None = None
    data_files: tuple[str, ...] = ()
    cleanup_failures: tuple[Failure, ...] = ()

    @property
    def failed(self) -> bool:
        return self.failure is not None or bool(self.cleanup_failures)


@dataclasses.dataclass(frozen=True)
class RunResult:
    root: pathlib.Path
    target: str | None
    seed: int | None
    duration: float
    tests: list[TestResult]
    discovery_errors: list[DiscoveryError]
    discovery_output: CapturedOutput
    workers: WorkerCount | None = None

    @property
    def replay_args(self) -> list[str]:
        args = (
            ["--seed", str(self.seed)] if self.tests and self.seed is not None else []
        )
        if self.workers is not None:
            args.extend(["-n", str(self.workers)])
        if self.target is not None:
            args.extend(["--", self.target])
        return args


def run_tests(
    tests: collections.abc.Iterable[TestCase], seed: int | None
) -> list[TestResult]:
    """
    Run the tests serially and return results in execution order.
    """
    return [run_test(test) for test in order_tests(tests, seed)]


def order_tests(
    tests: collections.abc.Iterable[TestCase], seed: int | None
) -> list[TestCase]:
    """
    Sort by test ID before shuffling so a replay is independent of the input
    order of the cases.
    """
    ordered = sorted(tests, key=lambda test: test.id)
    if seed is not None:
        random.Random(seed).shuffle(ordered)
    return ordered


def run_test(test: TestCase) -> TestResult:
    """
    Time one test call and capture exceptions, including SystemExit, as
    failures. Let KeyboardInterrupt propagate.
    """
    failure = None
    assertion = None
    call_site = None
    parameter = test.context_parameter
    context = Test() if parameter is not None else None
    cleanup_errors = []
    with capture_output() as output, test_data_context(test.path) as data_files:
        if test.data_file is not None:
            record_data_file(test.data_file)
        start = time.perf_counter()
        try:
            if parameter is None:
                test.function(*test.args)
            elif parameter.kind == inspect.Parameter.KEYWORD_ONLY:
                test.function(*test.args, **{parameter.name: context})
            else:
                test.function(context, *test.args)
        except BaseException as exc:  # noqa: BLE001 - Clean up before propagating.
            body_duration = time.perf_counter() - start
            try:
                if not isinstance(exc, (Exception, SystemExit)):
                    raise
                trace = snapshot_exception(exc)
                assertion = describe_assertion(exc, trace)
                call_site = find_call_site(exc, test.function)
                failure = Failure.from_traceback(trace)
            finally:
                cleanup_start = time.perf_counter()
                if context is not None:
                    cleanup_errors = context._finish(exc)
                duration = body_duration + (time.perf_counter() - cleanup_start)
        else:
            if context is not None:
                cleanup_errors = context._finish(None)
            duration = time.perf_counter() - start

        cleanup_failures = []
        for cleanup_error, traceback_at_raise in cleanup_errors:
            if not isinstance(cleanup_error, (Exception, SystemExit)):
                raise cleanup_error
            trace = snapshot_exception(cleanup_error, traceback_at_raise)
            cleanup_failures.append(Failure.from_traceback(trace))
    return TestResult(
        test.id,
        duration,
        failure,
        output,
        assertion,
        call_site,
        tuple(data_files),
        tuple(cleanup_failures),
    )
