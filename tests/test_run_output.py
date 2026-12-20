"""
Exercise completed run reports on terminals and redirected streams.
"""

import io
import os
from collections.abc import Generator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engtest import expect_error, param
from engtest.capture import CapturedOutput
from engtest.diagnostics import TracePaths
from engtest.differences import ValueDifference
from engtest.discovery import DiscoveryError
from engtest.execution import RunResult, TestResult
from engtest.failures import AssertionDetails, Failure
from engtest.progress import run_progress
from engtest.reporting import report


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        """
        Simulate an interactive output stream.
        """
        return True


# --- Helpers ---


def passing_report(stream: io.StringIO, **environment: str) -> str:
    """
    Render a single passing case in a controlled environment.
    """
    run = RunResult(Path.cwd(), None, 42, 0.25, [TestResult("test_ok", 0.1, None)], [], CapturedOutput())
    with patch.dict(os.environ, {"TERM": "xterm", **environment}, clear=True), redirect_stdout(stream):
        report(run, TracePaths())
    return stream.getvalue()


@contextmanager
def terminal_output(columns: int = 80) -> Generator[tuple[Terminal, Terminal]]:
    """
    Capture both interactive streams in a terminal with a known width.
    """
    out, err = Terminal(), Terminal()
    with (
        patch.dict(os.environ, {"TERM": "xterm", "COLUMNS": str(columns)}, clear=True),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        yield out, err


def abort_discovery() -> None:
    """
    Simulate an exception before any Test Cases start running.
    """
    with run_progress():
        raise RuntimeError("aborted")


# --- Tests ---


def test_pass_summary() -> None:
    """
    Show one green line on an interactive terminal without setup.
    """
    output = passing_report(Terminal())

    assert "32mPASS: 1 test passed in 0.25s" in output
    assert output.count("\n") == 1


@param("CI")
@param("NO_COLOR")
@param("CODEX_THREAD_ID")
@param("CLAUDECODE")
@param("CURSOR_AGENT")
@param("GITHUB_ACTIONS")
@param("CODEX_CI")
@param("AGENT")
def test_plain_terminal(marker: str) -> None:
    """
    Keep automation and NO_COLOR output plain even under forced colour.
    """
    output = passing_report(Terminal(), FORCE_COLOR="1", **{marker: "1"})

    assert output == "PASS: 1 test passed in 0.25s\n"


def test_plain_override() -> None:
    """
    Unrecognised agents can explicitly disable styling.
    """
    assert passing_report(Terminal(), ENGTEST_OUTPUT="plain") == "PASS: 1 test passed in 0.25s\n"


def test_redirected_output() -> None:
    """
    Colour overrides cannot add escapes to pipes or files.
    """
    assert passing_report(io.StringIO(), FORCE_COLOR="1") == "PASS: 1 test passed in 0.25s\n"


def test_dumb_terminal() -> None:
    """
    A terminal without colour support gets plain text.
    """
    assert passing_report(Terminal(), TERM="dumb") == "PASS: 1 test passed in 0.25s\n"


def test_interactive_progress() -> None:
    """
    Show Discovery immediately and replace the running count on one temporary line.
    """
    with terminal_output() as (out, err), run_progress() as progress:
        initial = err.getvalue()
        assert progress is not None
        progress(0, 2)
        progress(2, 2)

    assert "Discovering and selecting tests" in initial
    assert "Running tests 0/2" in err.getvalue()
    assert "Running tests 2/2" in err.getvalue()
    assert "\n" not in err.getvalue()
    assert err.getvalue().endswith(" " * len("Running tests 2/2") + "\r")
    assert out.getvalue() == ""


@param(False, True, {})
@param(True, False, {})
@param(True, True, {"ENGTEST_OUTPUT": "plain"})
@param(True, True, {"CI": "1"})
@param(True, True, {"AGENT": "1"})
@param(True, True, {"NO_COLOR": "1"})
@param(True, True, {"TERM": "dumb"})
def test_silent_progress(stdout_tty: bool, stderr_tty: bool, environment: dict[str, str]) -> None:
    """
    Avoid transient updates in plain sessions or when either stream is redirected.
    """
    out = Terminal() if stdout_tty else io.StringIO()
    err = Terminal() if stderr_tty else io.StringIO()

    with (
        patch.dict(os.environ, environment, clear=True),
        redirect_stdout(out),
        redirect_stderr(err),
        run_progress() as progress,
    ):
        assert progress is None

    assert out.getvalue() == ""
    assert err.getvalue() == ""


def test_progress_throttles_counts() -> None:
    """
    Skip rapid intermediate updates but always show the first and last count.
    """
    with (
        terminal_output() as (_, err),
        patch("time.monotonic", return_value=1.0) as clock,
        run_progress() as progress,
    ):
        assert progress is not None
        progress(0, 3)
        progress(1, 3)
        clock.return_value = 1.12
        progress(2, 3)
        progress(3, 3)

    assert "0/3" in err.getvalue()
    assert "1/3" not in err.getvalue()
    assert "2/3" in err.getvalue()
    assert "3/3" in err.getvalue()


def test_narrow_progress() -> None:
    """
    Keep the count visible when the full running message would wrap.
    """
    with terminal_output(12) as (_, err), run_progress() as progress:
        assert progress is not None
        progress(0, 300)
        progress(300, 300)

    assert "0/300" in err.getvalue()
    assert "300/300" in err.getvalue()
    assert all(len(line) < 12 for line in err.getvalue().split("\r"))


def test_partial_progress() -> None:
    """
    Flush the latest count when a worker error prevents a complete run.
    """
    with (
        terminal_output() as (_, err),
        patch("time.monotonic", return_value=1.0),
        run_progress() as progress,
    ):
        assert progress is not None
        progress(0, 2)
        progress(1, 2)

    assert "1/2" in err.getvalue()
    assert "2/2" not in err.getvalue()


# --- Failures ---


def test_failed_run() -> None:
    """
    Highlight failure details without interpreting markup or splitting replay commands.
    """
    target = "tests/test_cart.py::test_discount[red]"
    failure = Failure("AssertionError", "", "", ("test_cart.py", 9), "", [])
    diff = ValueDifference("[0]", "changed", "90", "100")
    assertion = AssertionDetails("assert prices == [90]", "[90]", "[100]", (diff,))
    case = TestResult(target, 0.1, failure, assertion=assertion)
    run = RunResult(Path.cwd(), target, 42, 0.25, [case, case], [], CapturedOutput())
    stream = Terminal()

    with patch.dict(os.environ, {"TERM": "xterm", "COLUMNS": "20"}, clear=True), redirect_stdout(stream):
        report(run, TracePaths())

    output = stream.getvalue()
    assert output.count("\n\n\x1b[1;31mFAIL " + target) == 2
    assert "36m  Location: test_cart.py:9" in output
    assert "32m  Expected: [90]" in output
    assert "31m  Actual: [100]" in output
    assert "32mexpected 90" in output
    assert "31mgot 100" in output
    assert f"engtest --seed 42 -- '{target}'" in output


def test_discovery_error_streams() -> None:
    """
    Redirected summaries stay plain when stderr is interactive.
    """
    error = DiscoveryError("test_cart.py", "invalid row")
    run = RunResult(Path.cwd(), None, None, 0.1, [], [error], CapturedOutput())
    out, err = io.StringIO(), Terminal()

    with patch.dict(os.environ, {"TERM": "xterm"}, clear=True), redirect_stdout(out), redirect_stderr(err):
        report(run, TracePaths())

    assert out.getvalue() == "FAIL: 0 passed, 0 failed, 1 discovery error in 0.10s\nReplay: engtest\n"
    assert "31mERROR test_cart.py: invalid row" in err.getvalue()


def test_progress_clears_on_error() -> None:
    """
    Keep the message and cleanup on a single narrow line when Discovery aborts.
    """
    with terminal_output(12) as (_, err):
        expect_error(RuntimeError, abort_discovery)

    assert err.getvalue() == "Discovering\r           \r"
