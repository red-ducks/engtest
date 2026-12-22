"""
Run collected tests and record their outcomes.
"""

import collections.abc
import contextlib
import dataclasses
import pathlib
import random
import time
from typing import TYPE_CHECKING

from engtest._cli import Command, command_context
from engtest._patch import patch_context
from engtest._testdata import (
    record_data_file,
    temporary_data_context,
    test_data_context,
)
from engtest.capture import CapturedOutput, capture_context, capture_output
from engtest.configuration import WorkerCount
from engtest.discovery import DiscoveryError, TestCase
from engtest.failures import (
    AssertionDetails,
    Failure,
    describe_assertion,
    find_call_site,
    snapshot_exception,
)

if TYPE_CHECKING:
    from engtest.progress import Progress
    from engtest.selection import Selection


@dataclasses.dataclass(frozen=True)
class ExecutionOptions:
    """
    Execution settings shared by serial and parallel runs.
    """

    root: pathlib.Path
    seed: int | None
    progress: "Progress | None" = None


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
    commands: tuple[Command, ...] = ()
    unobserved_subprocess: bool = False


@dataclasses.dataclass(frozen=True)
class ExecutionResult:
    """
    Completed test results and discovery errors encountered during execution.
    """

    tests: list[TestResult]
    discovery_errors: list[DiscoveryError]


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
    selection: "Selection | None" = None
    replay_all: bool = False
    suites: tuple[str, ...] = ()
    suite_override: str | None = None

    @property
    def replay_args(self) -> list[str]:
        """
        Reconstruct CLI arguments for the selected scope, worker count, and Seed.
        """
        args = ["--seed", str(self.seed)] if self.tests and self.seed is not None else []
        if self.workers is not None:
            args.extend(["-n", str(self.workers)])
        if self.replay_all:
            args.append("--all")
        if self.suite_override is not None:
            args.append(f"--suite={self.suite_override}")
        if self.target is not None:
            args.extend(["--", self.target])
        return args


CaseContext = collections.abc.Callable[[str], contextlib.AbstractContextManager[None]]


def run_tests(
    tests: collections.abc.Iterable[TestCase],
    seed: int | None,
    case_context: CaseContext | None = None,
    progress: "Progress | None" = None,
) -> ExecutionResult:
    """
    Run the tests serially and return results in execution order.
    """
    ordered = order_tests(tests, seed)
    results = []
    for test in ordered:
        record_result(results, run_test(test, case_context), len(ordered), progress)
    return ExecutionResult(results, [])


def record_result(results: list[TestResult], result: TestResult, total: int, progress: "Progress | None") -> None:
    """
    Advance progress only after receiving a Test Result outside output capture.
    """
    results.append(result)
    if progress is not None:
        progress(len(results), total)


def order_tests(tests: collections.abc.Iterable[TestCase], seed: int | None) -> list[TestCase]:
    """
    Sort by test ID before shuffling so a replay is independent of the input
    order of the cases.
    """
    ordered = sorted(tests, key=lambda test: test.id)
    if seed is not None:
        random.Random(seed).shuffle(ordered)
    return ordered


def run_test(test: TestCase, case_context: CaseContext | None = None) -> TestResult:
    """
    Time one test call and capture exceptions, including SystemExit, as
    failures. Let KeyboardInterrupt propagate.
    """
    failure, assertion, call_site = None, None, None
    with capture_output() as output, test_data_context(test.path) as data_files:
        record_data_file(test.data_file)
        start = time.perf_counter()
        try:
            with command_context() as commands, temporary_data_context():
                try:
                    context = case_context(test.id) if case_context else contextlib.nullcontext()
                    with context, patch_context(), capture_context():
                        test.function()
                except (Exception, SystemExit) as exc:  # noqa: BLE001 - Record test failures.
                    duration = time.perf_counter() - start
                    failure, assertion, call_site = _failure_details(exc, test)
                else:
                    duration = time.perf_counter() - start
        except OSError as exc:
            duration = time.perf_counter() - start
            if failure is None:
                failure = Failure.from_traceback(snapshot_exception(exc))
    return TestResult(
        id=test.id,
        duration=duration,
        failure=failure,
        output=output,
        assertion=assertion,
        call_site=call_site,
        data_files=tuple(data_files),
        commands=tuple(commands) if failure else (),
        unobserved_subprocess=commands.incomplete,
    )


def _failure_details(
    exc: BaseException, test: TestCase
) -> tuple[Failure, AssertionDetails | None, tuple[str, int] | None]:
    """
    Snapshot the failure and locate the failed assertion before cleanup.
    """
    trace = snapshot_exception(exc)
    assertion = describe_assertion(exc, trace)
    call_site = find_call_site(exc, test.function)
    return Failure.from_traceback(trace), assertion, call_site
