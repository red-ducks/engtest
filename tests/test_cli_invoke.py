import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from functools import partial
from pathlib import Path

from engtest import capture, cli, data, expect_error, param

# --- Helpers ---


def greet() -> int:
    """
    Exercise literal arguments and separate text streams in the chosen directory.
    """
    Path("name").write_text(sys.argv[1], encoding="utf-8")
    print(sys.argv[0], sys.stdin.read())
    print("warning", file=sys.stderr)
    sys.stderr.close()
    return 7


def settings() -> None:
    """
    Observe the caller's settings before changing process state.
    """
    print(sys.argv[0], os.environ.get("MODE"), "PATH" in os.environ, repr(sys.stdin.read()))
    os.environ["MODE"] = "changed"
    os.environ["ADDED_BY_CLI"] = "added"
    os.chdir("..")
    sys.argv.clear()


def state() -> tuple:
    """
    Snapshot visible process state across invocations.
    """
    env = tuple(os.getenv(key) for key in ("MODE", "ADDED_BY_CLI", "PATH"))
    return Path.cwd(), sys.argv, sys.argv.copy(), sys.stdin, sys.stdout, sys.stderr, env


def fail(error: BaseException) -> None:
    """
    Change settings before raising the given error.
    """
    settings()
    sys.stderr.close()
    raise error


# --- Tests ---


def test_invoke() -> None:
    """
    Keep command output separate from the surrounding test's output.
    """
    root = data.tempdir()
    output = capture()
    print("before")

    result = cli.invoke(greet, "Buy milk", cwd=root, stdin="hello")
    print("after", file=sys.stderr)

    assert result == cli.Result(7, "greet hello\n", "warning\n")
    assert (root / "name").read_text(encoding="utf-8") == "Buy milk"
    assert output.stdout == "before\n"
    assert output.stderr == "after\n"


def test_repeated_calls() -> None:
    """
    Restore all settings between two calls in the same worker.
    """
    root = data.tempdir()
    before = state()
    options = {"MODE": "test", "PATH": None}

    first = cli.invoke(settings, cwd=root, prog="todo", env=options)
    after = state()
    second = cli.invoke(settings, cwd=root, env=options)

    assert first == cli.Result(0, "todo test False ''\n", "")
    assert second == cli.Result(0, "settings test False ''\n", "")
    assert after == before
    assert state() == before


@param(None, 0, "")
@param(4, 4, "")
@param("bad argument", 1, "bad argument\n")
def test_system_exit(code: int | str | None, expected: int, stderr: str) -> None:
    """
    Translate console exits after writing output and changing state.
    """
    main = partial(fail, SystemExit(code))
    before = state()

    result = cli.invoke(main, cwd=data.tempdir(), prog="main", env={"MODE": "cli", "PATH": None})

    assert result == cli.Result(expected, "main cli False ''\n", stderr)
    assert state() == before


# --- Failures ---


def test_exception_cleanup() -> None:
    """
    Propagate an unexpected exception unchanged after restoring the caller.
    """
    before = state()
    failure = ValueError("unexpected")

    error = expect_error(ValueError, cli.invoke, partial(fail, failure), cwd=data.tempdir())

    assert error is failure
    assert state() == before


def test_background_thread() -> None:
    """
    Refuse to redirect a worker's streams from another thread with a copied context.
    """
    root = data.tempdir()

    with ThreadPoolExecutor() as pool:
        call = pool.submit(copy_context().run, cli.invoke, settings, cwd=root)
        error = expect_error(RuntimeError, call.result)

    assert "main thread" in str(error)


def test_partial_environment_setup() -> None:
    """
    Restore applied settings even when a later override fails.
    """
    before = state()
    overrides = {"MODE": "cli", "INVALID=KEY": "bad"}

    expect_error(ValueError, cli.invoke, settings, cwd=data.tempdir(), env=overrides)

    assert state() == before
