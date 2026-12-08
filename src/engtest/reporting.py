"""
Render concise, plain-text outcomes from completed runs.
"""

import json
import os
import pathlib
import shlex
import sys

from engtest.diagnostics import TracePaths
from engtest.discovery import DiscoveryError
from engtest.execution import RunResult, TestResult
from engtest.failures import Failure


def report(run: RunResult, paths: TracePaths) -> None:
    """
    Print the run summary and actionable failure details.
    """
    if not run.tests and not run.discovery_errors:
        selection = f" for {_one_line(run.target)}" if run.target else ""
        print(f"No tests found{selection}")
        return

    failures = [
        (index, test)
        for index, test in enumerate(run.tests)
        if test.failure is not None
    ]
    if not failures and not run.discovery_errors:
        passed = len(run.tests)
        tests = "test" if passed == 1 else "tests"
        print(f"PASS: {passed} {tests} passed in {run.duration:.2f}s")
        return

    lines = _failure_header(run, len(failures))
    for index, test in failures:
        lines.extend(_test_failure(run.root, test, paths.tests.get(index)))
    print("\n".join(lines), flush=True)

    for index, error in enumerate(run.discovery_errors):
        trace = paths.discovery_errors.get(index)
        print("\n".join(_discovery_error(run.root, error, trace)), file=sys.stderr)


def _failure_header(run: RunResult, failed: int) -> list[str]:
    passed = len(run.tests) - failed
    counts = f"{passed} passed, {failed} failed"
    if run.discovery_errors:
        count = len(run.discovery_errors)
        errors = "error" if count == 1 else "errors"
        counts += f", {count} discovery {errors}"

    lines = [f"FAIL: {counts} in {run.duration:.2f}s"]
    if run.tests and run.seed is not None:
        lines.append(f"Seed: {run.seed}")

    command = ["engtest", *run.replay_args]
    if os.name == "nt" or not all(argument.isprintable() for argument in command):
        lines.append(f"Replay argv: {json.dumps(command)}")
    else:
        lines.append(f"Replay: {shlex.join(command)}")
    return lines


def _discovery_error(
    root: pathlib.Path, error: DiscoveryError, trace: str | None
) -> list[str]:
    lines = [f"ERROR {_one_line(error.path)}: {_excerpt(error.message)}"]
    location = error.location
    if location is None and error.failure is not None:
        location = error.failure.location
    if location is not None:
        lines.append(f"  Location: {_source_location(root, *location)}")
    if error.failure is not None:
        lines.append(f"  Exception: {_exception_summary(error.failure)}")
    if trace is not None:
        lines.append(f"  Trace: {trace}")
    return lines


def _test_failure(root: pathlib.Path, test: TestResult, trace: str | None) -> list[str]:
    failure = test.failure
    assert failure is not None
    lines = [f"FAIL {_one_line(test.id)}"]
    location = None
    if failure.location is not None:
        location = _source_location(root, *failure.location)
        lines.append(f"  Location: {location}")

    assertion = test.assertion
    if assertion is None:
        lines.append(f"  Exception: {_exception_summary(failure)}")
    else:
        source = " ".join(line.strip() for line in assertion.source.splitlines())
        lines.append(f"  Assertion: {_excerpt(source)}")
        if assertion.expected is not None and assertion.actual is not None:
            lines.append(f"  Expected: {_excerpt(assertion.expected)}")
            lines.append(f"  Actual: {_excerpt(assertion.actual)}")
        if failure.message:
            lines.append(f"  Message: {_excerpt(failure.message)}")

    if test.call_site is not None:
        call_site = _source_location(root, *test.call_site)
        if call_site != location:
            lines.append(f"  Called from: {call_site}")
    if trace is not None:
        lines.append(f"  Trace: {trace}")
    return lines


def _source_location(root: pathlib.Path, filename: str, line: int | str | None) -> str:
    path = pathlib.Path(filename)
    if path.is_relative_to(root):
        path = path.relative_to(root)
    label = _one_line(path.as_posix())
    return f"{label}:{line}" if line is not None else label


def _exception_summary(failure: Failure) -> str:
    if failure.summary_message:
        return f"{failure.name}: {_excerpt(failure.summary_message)}"
    return failure.name


def _one_line(value: str) -> str:
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in value)


def _excerpt(value: str) -> str:
    text = _one_line(value.strip())
    return text if len(text) <= 240 else text[:237] + "..."
