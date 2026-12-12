"""
Render concise outcomes from completed runs.
"""

from __future__ import annotations

import json
import os
import pathlib
import shlex
import sys
from typing import TYPE_CHECKING, TextIO

from engtest.differences import SetDifference

if TYPE_CHECKING:
    from rich.text import Text

    from engtest.diagnostics import TracePaths
    from engtest.differences import Difference
    from engtest.discovery import DiscoveryError
    from engtest.execution import RunResult, TestResult
    from engtest.failures import AssertionDetails, Failure

_MAX_DIFF_LINES = 10
_DIFF_PART_LENGTH = 70


_PLAIN_MARKERS = {
    "NO_COLOR",
    "CI",
    "GITHUB_ACTIONS",
    "GITLAB_CI",
    "JENKINS_URL",
    "TF_BUILD",
    "AGENT",
    "CODEX_THREAD_ID",
    "CODEX_CI",
    "CLAUDECODE",
    "CURSOR_AGENT",
    "GEMINI_CLI",
}


def use_colour(stream: TextIO) -> bool:
    """
    Agents and CI can allocate a terminal too.
    """
    if not stream.isatty() or os.environ.get("ENGTEST_OUTPUT") == "plain":
        return False
    if os.environ.get("TERM", "").lower() in {"dumb", "unknown"}:
        return False
    return _PLAIN_MARKERS.isdisjoint(os.environ)


def _print_report(stream: TextIO, *sections: list[Text]) -> None:
    """
    Keep copyable commands intact even on narrow terminals.
    """
    if not use_colour(stream):
        print("\n".join(line.plain for lines in sections for line in lines), file=stream, flush=True)
        return
    from rich.console import Console
    from rich.text import Text

    blocks = [Text("\n").join(lines) for lines in sections]
    Console(file=stream).print(Text("\n\n").join(blocks), soft_wrap=True)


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
        summary = f"PASS: {passed} {tests} passed in {run.duration:.2f}s"
        if not use_colour(sys.stdout):
            print(summary, flush=True)
            return
        from rich.text import Text

        _print_report(sys.stdout, [Text(summary, "bold green")])
        return

    header = _failure_header(run, len(failures))
    cases = [_test_failure(run.root, test, paths.tests.get(index)) for index, test in failures]
    _print_report(sys.stdout, header, *cases)

    for index, error in enumerate(run.discovery_errors):
        trace = paths.discovery_errors.get(index)
        _print_report(sys.stderr, _discovery_error(run.root, error, trace))


def _report_selection(run: RunResult) -> None:
    """
    Explain when the runner used the full suite or selected affected Test Cases.
    """
    selection = run.selection
    if selection is None:
        return
    if selection.mode == "full" and (run.replay_all or (run.root / ".git").exists()):
        print(f"Running full suite ({_one_line(selection.reason)})")
    elif selection.mode == "suite":
        suites = ", ".join(_one_line(name) for name in run.suites)
        print(f"Running named suites {suites} ({_one_line(selection.reason)})")
    elif selection.mode == "selected" and run.tests:
        print(f"Selected {len(selection.included)} Test Cases, skipped {selection.skipped}")


def _failure_header(run: RunResult, failed: int) -> list[Text]:
    """
    Summarize the failed run and include an exact replay command or argv.
    """
    from rich.text import Text

    passed = len(run.tests) - failed
    counts = f"{passed} passed, {failed} failed"
    if run.discovery_errors:
        count = len(run.discovery_errors)
        errors = "error" if count == 1 else "errors"
        counts += f", {count} discovery {errors}"

    lines = [Text(f"FAIL: {counts} in {run.duration:.2f}s", "bold red")]
    if run.tests and run.seed is not None:
        lines.append(Text(f"Seed: {run.seed}", "dim"))

    command = ["engtest", *run.replay_args]
    if os.name == "nt" or not all(argument.isprintable() for argument in command):
        lines.append(Text(f"Replay argv: {json.dumps(command)}", "bold"))
    else:
        lines.append(Text(f"Replay: {shlex.join(command)}", "bold"))
    return lines


def _discovery_error(root: pathlib.Path, error: DiscoveryError, trace: str | None) -> list[Text]:
    """
    Render a Discovery Error with its available source, exception, and trace.
    """
    from rich.text import Text

    lines = [Text(f"ERROR {_one_line(error.path)}: {_excerpt(error.message)}", "bold red")]
    location = error.location
    if location is None and error.failure is not None:
        location = error.failure.location
    if location is not None:
        lines.append(Text(f"  Location: {source_location(root, *location)}", "cyan"))
    if error.failure is not None:
        lines.append(Text(f"  Exception: {_exception_summary(error.failure)}", "red"))
    if trace is not None:
        lines.append(Text(f"  Trace: {trace}", "dim"))
    return lines


def _test_failure(root: pathlib.Path, test: TestResult, trace: str | None) -> list[Text]:
    """
    Render a Test Case failure with assertion details and its call site.
    """
    from rich.text import Text

    failure = test.failure
    assert failure is not None
    lines = [Text(f"FAIL {_one_line(test.id)}", "bold red")]
    location = None
    if failure.location is not None:
        location = source_location(root, *failure.location)
        lines.append(Text(f"  Location: {location}", "cyan"))

    if test.assertion is None:
        lines.append(Text(f"  Exception: {_exception_summary(failure)}", "red"))
    else:
        lines.extend(_assertion_report(test.assertion, failure.message))

    if test.call_site is not None:
        call_site = source_location(root, *test.call_site)
        if call_site != location:
            lines.append(Text(f"  Called from: {call_site}", "cyan"))
    if trace is not None:
        lines.append(Text(f"  Trace: {trace}", "dim"))
    return lines


def assertion_lines(assertion: AssertionDetails, message: str) -> list[str]:
    """
    Provide the same assertion details as plain text for lint.
    """
    return [line.plain for line in _assertion_report(assertion, message)]


def _assertion_report(assertion: AssertionDetails, message: str) -> list[Text]:
    """
    Format assertion details for terminal output with a bounded structural diff.
    """
    from rich.text import Text

    source = " ".join(line.strip() for line in assertion.source.splitlines())
    lines = [Text(f"  Assertion: {_excerpt(source)}", "bold")]
    if assertion.expected is not None and assertion.actual is not None:
        lines.append(Text(f"  Expected: {_excerpt(assertion.expected)}", "green"))
        lines.append(Text(f"  Actual: {_excerpt(assertion.actual)}", "red"))
    if assertion.diff:
        lines.append(Text("  Diff:", "bold"))
        lines.extend(_difference_line(diff) for diff in assertion.diff[:_MAX_DIFF_LINES])
        omitted = len(assertion.diff) - _MAX_DIFF_LINES
        if omitted > 0:
            lines.append(Text(f"    ... {omitted} more", "dim"))
    if message:
        lines.append(Text(f"  Message: {_excerpt(message)}", "yellow"))
    return lines


def _difference_line(diff: Difference) -> Text:
    """
    Describe one changed value or collection entry at its structural path.
    """
    from rich.text import Text

    path = _excerpt(diff.path or "<root>", _DIFF_PART_LENGTH)
    line = Text(f"    {path}: ", "cyan")
    if isinstance(diff, SetDifference):
        parts = []
        for label, members, style in (("missing", diff.missing, "green"), ("extra", diff.extra, "red")):
            if members:
                changes = ", ".join(f"{label} member {member}" for member in members)
                parts.append(Text(_excerpt(changes, _DIFF_PART_LENGTH), style))
        return line.append(Text(", ").join(parts))

    expected = _excerpt(diff.expected or "", _DIFF_PART_LENGTH)
    actual = _excerpt(diff.actual or "", _DIFF_PART_LENGTH)
    match diff.kind:
        case "changed":
            return line.append(f"expected {expected}", "green").append(", ").append(f"got {actual}", "red")
        case "missing_key":
            return line.append(f"missing key with expected value {expected}", "green")
        case "extra_key":
            return line.append(f"extra key with value {actual}", "red")
        case "missing_item":
            return line.append(f"missing item {expected}", "green")
        case "extra_item":
            return line.append(f"extra item {actual}", "red")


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
