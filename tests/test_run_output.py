"""
Exercise completed run reports on terminals and redirected streams.
"""

import io
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engtest import param
from engtest.capture import CapturedOutput
from engtest.diagnostics import TracePaths
from engtest.differences import ValueDifference
from engtest.discovery import DiscoveryError
from engtest.execution import RunResult, TestResult
from engtest.failures import AssertionDetails, Failure
from engtest.reporting import report


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        """
        Simulate an interactive output stream.
        """
        return True


def passing_report(stream: io.StringIO, **environment: str) -> str:
    """
    Render a single passing case in a controlled environment.
    """
    run = RunResult(Path.cwd(), None, 42, 0.25, [TestResult("test_ok", 0.1, None)], [], CapturedOutput())
    with patch.dict(os.environ, {"TERM": "xterm", **environment}, clear=True), redirect_stdout(stream):
        report(run, TracePaths())
    return stream.getvalue()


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
