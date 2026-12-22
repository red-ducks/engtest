import os
import subprocess
import sys
from contextvars import Context, copy_context
from functools import partial
from pathlib import Path

from engtest import cli, data, expect_error, param
from engtest.discovery import TestCase
from engtest.execution import run_test

# --- Tests ---


def test_literal_arguments_and_exit_status() -> None:
    """
    Preserve argument boundaries, separate streams and return a failing status.
    """
    root = data.tempdir()
    script = "import sys; print(sys.argv[1]); print('problem', file=sys.stderr); sys.exit(7)"

    result = cli.run(sys.executable, "-c", script, "Buy milk; $HOME", cwd=root)

    assert result.exit_code == 7
    assert result.stdout == "Buy milk; $HOME\n"
    assert result.stderr == "problem\n"


def test_workspace_and_child_settings() -> None:
    """
    Share files across commands while isolating environment overrides and input.
    """
    root = data.tempdir()
    save = "import os, sys; open('task', 'w').write(os.environ['LABEL'] + sys.stdin.read())"
    read = "import os, sys; print(open('task').read() + sys.stdin.read()); print('PATH' in os.environ)"
    before = os.environ.get("LABEL")

    first = cli.run(sys.executable, "-c", save, cwd=root, env={"LABEL": "add "}, stdin="Buy milk")
    second = cli.run(sys.executable, "-c", read, cwd=root, env={"PATH": None})

    assert first.exit_code == 0
    assert second.stdout == "add Buy milk\nFalse\n"
    assert os.environ.get("LABEL") == before


def test_track_python_script() -> None:
    """
    Preserve literal arguments and stdin when a project script opts in.
    """
    script = Path(__file__).parent / "data" / "cli_script.py"
    root = data.tempdir()

    result = cli.run(sys.executable, script, "two words", cwd=root, stdin="input", track_python=True)

    assert result.exit_code == 0
    assert result.stdout == "two words input\n"
    assert result.stderr == ""
    assert not list(root.iterdir())


# --- Failures ---


def test_tracking_without_collector() -> None:
    """
    Leave an uninstrumented interpreter command usable and ineligible for skipping.
    """
    root = data.tempdir()
    script = Path(__file__).parent / "data" / "cli_script.py"
    run = partial(cli.run, sys.executable, script, "test", cwd=root, track_python=True)

    result = run_test(TestCase("inner", run))

    assert result.failure is None
    assert result.unobserved_subprocess


def test_unsupported_tracking() -> None:
    """
    An unsupported command still uses normal launch semantics.
    """
    root = data.tempdir()

    result = cli.run(sys.executable, "-c", "print(42)", cwd=root, track_python=True)

    assert result == cli.Result(0, "42\n", "")


def test_timeout() -> None:
    """
    Stop a stalled command and surface the requested timeout.
    """
    root = data.tempdir()
    script = "import time; print('started', flush=True); time.sleep(30)"

    error = expect_error(
        subprocess.TimeoutExpired, cli.run, sys.executable, "-c", script, cwd=root, stdin="x" * 200000, timeout=0.5
    )

    assert error.timeout == 0.5
    assert error.stdout == b"started\n"


@param(0)
@param(float("inf"))
@param(float("nan"))
def test_invalid_timeout(timeout: float) -> None:
    """
    Reject nonpositive or unbounded waits before starting a command.
    """
    root = data.tempdir()

    error = expect_error(ValueError, cli.run, "missing-program", cwd=root, timeout=timeout)

    assert "timeout" in str(error)


def test_expired_command_context() -> None:
    """
    Prevent a copied context from attributing a command to a finished case.
    """
    contexts: list[Context] = []
    run_test(TestCase("inner", lambda: contexts.append(copy_context())))

    error = expect_error(RuntimeError, contexts[0].run, cli.run, "git", "--version", cwd=data.tempdir())

    assert "executing Engtest Test Case" in str(error)
