"""
Render concise, plain-text outcomes from completed runs.
"""

from __future__ import annotations

import json
import os
import pathlib
import shlex
import sys
from typing import TYPE_CHECKING

from engtest.differences import SetDifference

if TYPE_CHECKING:
    from engtest.diagnostics import TracePaths
    from engtest.differences import Difference
    from engtest.discovery import DiscoveryError
    from engtest.execution import RunResult, TestResult
    from engtest.failures import AssertionDetails, Failure

_MAX_DIFF_LINES = 10
_DIFF_PART_LENGTH = 70


def report(run: RunResult, paths: TracePaths) -> None:
    """
    Print the run summary and actionable failure details.
    """
    _report_selection(run)
    if not run.tests and not run.discovery_errors:
        if run.selection is not None and run.selection.mode == "selected":
            print(f"No affected Test Cases ({run.selection.skipped} skipped)")
            return
        selection = f" for {_one_line(run.target)}" if run.target else ""
        print(f"No tests found{selection}")
        return

    failures = [(index, test) for index, test in enumerate(run.tests) if test.failure is not None]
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


def _report_selection(run: RunResult) -> None:
    """
    Explain when the runner used the full suite or selected affected Test Cases.
    """
    selection = run.selection
    if selection is None:
        return
    if selection.mode == "full" and (run.replay_all or (run.root / ".git").exists()):
        print(f"Running full suite ({_one_line(selection.reason)})")
    elif selection.mode == "selected" and run.tests:
        print(f"Selected {len(selection.included)} Test Cases, skipped {selection.skipped}")


def _failure_header(run: RunResult, failed: int) -> list[str]:
    """
    Summarize the failed run and include an exact replay command or argv.
    """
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


def _discovery_error(root: pathlib.Path, error: DiscoveryError, trace: str | None) -> list[str]:
    """
    Render a Discovery Error with its available source, exception, and trace.
    """
    lines = [f"ERROR {_one_line(error.path)}: {_excerpt(error.message)}"]
    location = error.location
    if location is None and error.failure is not None:
        location = error.failure.location
    if location is not None:
        lines.append(f"  Location: {source_location(root, *location)}")
    if error.failure is not None:
        lines.append(f"  Exception: {_exception_summary(error.failure)}")
    if trace is not None:
        lines.append(f"  Trace: {trace}")
    return lines


def _test_failure(root: pathlib.Path, test: TestResult, trace: str | None) -> list[str]:
    """
    Render a Test Case failure with assertion details and its call site.
    """
    failure = test.failure
    assert failure is not None
    lines = [f"FAIL {_one_line(test.id)}"]
    location = None
    if failure.location is not None:
        location = source_location(root, *failure.location)
        lines.append(f"  Location: {location}")

    if test.assertion is None:
        lines.append(f"  Exception: {_exception_summary(failure)}")
    else:
        lines.extend(assertion_lines(test.assertion, failure.message))

    if test.call_site is not None:
        call_site = source_location(root, *test.call_site)
        if call_site != location:
            lines.append(f"  Called from: {call_site}")
    if trace is not None:
        lines.append(f"  Trace: {trace}")
    return lines


def assertion_lines(assertion: AssertionDetails, message: str) -> list[str]:
    """
    Format assertion details for terminal output with a bounded structural diff.
    """
    source = " ".join(line.strip() for line in assertion.source.splitlines())
    lines = [f"  Assertion: {_excerpt(source)}"]
    if assertion.expected is not None and assertion.actual is not None:
        lines.append(f"  Expected: {_excerpt(assertion.expected)}")
        lines.append(f"  Actual: {_excerpt(assertion.actual)}")
    if assertion.diff:
        lines.append("  Diff:")
        lines.extend(_difference_line(diff) for diff in assertion.diff[:_MAX_DIFF_LINES])
        omitted = len(assertion.diff) - _MAX_DIFF_LINES
        if omitted > 0:
            lines.append(f"    ... {omitted} more")
    if message:
        lines.append(f"  Message: {_excerpt(message)}")
    return lines


def _difference_line(diff: Difference) -> str:
    """
    Describe one changed value or collection entry at its structural path.
    """
    if isinstance(diff, SetDifference):
        parts = []
        for label, members in (("missing", diff.missing), ("extra", diff.extra)):
            if members:
                changes = ", ".join(f"{label} member {member}" for member in members)
                parts.append(_excerpt(changes, _DIFF_PART_LENGTH))
        detail = ", ".join(parts)
    else:
        expected = _excerpt(diff.expected or "", _DIFF_PART_LENGTH)
        actual = _excerpt(diff.actual or "", _DIFF_PART_LENGTH)
        match diff.kind:
            case "changed":
                detail = f"expected {expected}, got {actual}"
            case "missing_key":
                detail = f"missing key with expected value {expected}"
            case "extra_key":
                detail = f"extra key with value {actual}"
            case "missing_item":
                detail = f"missing item {expected}"
            case "extra_item":
                detail = f"extra item {actual}"
    path = _excerpt(diff.path or "<root>", _DIFF_PART_LENGTH)
    return f"    {path}: {detail}"


def source_location(root: pathlib.Path, filename: str, line: int | str | None) -> str:
    """
    Format a source path and line for a single-line diagnostic.
    """
    path = pathlib.Path(filename)
    if path.is_relative_to(root):
        path = path.relative_to(root)
    label = _one_line(path.as_posix())
    return f"{label}:{line}" if line is not None else label


def _exception_summary(failure: Failure) -> str:
    """
    Combine an exception's type with its concise summary when available.
    """
    if failure.summary_message:
        return f"{failure.name}: {_excerpt(failure.summary_message)}"
    return failure.name


def terminal_label(value: str) -> str:
    """
    Keep a label on one line even when stdout cannot encode the original text.
    """
    encoding = sys.stdout.encoding or "utf-8"
    return _one_line(value).encode(encoding, errors="backslashreplace").decode(encoding)


def _one_line(value: str) -> str:
    """
    Escape nonprintable characters so a diagnostic stays on one line.
    """
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in value)


def _excerpt(value: str, limit: int = 240) -> str:
    """
    Trim a diagnostic excerpt to a printable line of the requested length.
    """
    # Escaping emits at least one character per input character.
    text = _one_line(value.strip()[: limit + 1])
    return text if len(text) <= limit else text[: limit - 3] + "..."
