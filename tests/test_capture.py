import sys
from contextvars import Context, copy_context

from engtest import capture, expect_error, param
from engtest.capture import Output
from engtest.discovery import TestCase
from engtest.execution import run_test

# --- Helpers ---


def _record(views: list[Output], contexts: list[Context], fail: bool) -> None:
    """
    Keep references beyond the lifetime of the inner Test Case.
    """
    views.append(capture())
    contexts.append(copy_context())
    print("inner")
    if fail:
        raise ValueError("failure")


# --- Tests ---


def test_read_python_output() -> None:
    """
    Start at the call and keep both streams readable as more text arrives.
    """
    print("setup")
    output = capture()
    print("Ready")
    sys.stderr.write("warning")
    first = output.stdout, output.stderr

    print("stopped", end="")

    assert first == ("Ready\n", "warning")
    assert output.stdout == "Ready\nstopped"
    assert output.stderr == "warning"


def test_independent_views() -> None:
    """
    Clear only the selected view and keep recording both streams.
    """
    first = capture()
    print("one")
    second = capture()
    print("two", file=sys.stderr)
    earlier = first.stdout

    first.clear()

    print("three")
    assert earlier == "one\n"
    assert first.stdout == "three\n"
    assert first.stderr == ""
    assert second.stdout == "three\n"
    assert second.stderr == "two\n"


# --- Failures ---


def test_requires_running_case() -> None:
    """
    Reject calls outside a running Test Case.
    """
    error = expect_error(RuntimeError, Context().run, capture)

    assert "capture() requires an executing Engtest Test Case" in str(error)


@param(False)
@param(True)
def test_cleanup(fail: bool) -> None:
    """
    Restore streams and expire views and copied contexts on either outcome.
    """
    views: list[Output] = []
    contexts: list[Context] = []
    outer = capture()
    before = sys.stdout.write, sys.stderr.write

    result = run_test(TestCase("inner", lambda: _record(views, contexts, fail)))

    assert outer.stdout == ""
    assert (result.failure is not None) == fail
    assert (sys.stdout.write, sys.stderr.write) == before
    assert expect_error(RuntimeError, contexts[0].run, capture)
    assert expect_error(RuntimeError, getattr, views[0], "stdout")
    assert expect_error(RuntimeError, views[0].clear)
