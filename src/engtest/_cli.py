"""
Run real commands from Test Cases.
"""

import contextlib
import dataclasses
import math
import os
import signal
import subprocess
import tempfile
from collections import deque
from collections.abc import Generator, Mapping
from contextvars import ContextVar


@dataclasses.dataclass(frozen=True)
class Result:
    exit_code: int
    stdout: str = dataclasses.field(repr=False)
    stderr: str = dataclasses.field(repr=False)


@dataclasses.dataclass(repr=False)
class Command:
    argv: tuple[str, ...]
    cwd: str
    exit_code: int | None = None
    timed_out: bool = False
    stdout: str = ""
    stderr: str = ""


class _History(deque[Command]):
    closed = False


_current: ContextVar[_History | None] = ContextVar("engtest_commands", default=None)


@contextlib.contextmanager
def command_context() -> Generator[deque[Command]]:
    """
    Keep only the most recent commands for this Test Case.
    """
    commands = _History(maxlen=10)
    token = _current.set(commands)
    try:
        yield commands
    finally:
        commands.closed = True
        _current.reset(token)


def _excerpt(text: str, limit: int = 4096) -> str:
    """
    Bound failure diagnostics independently of the text available to assertions.
    """
    if len(text) <= limit:
        return text
    return text[:limit] + "...[truncated]"


def _record(argv: tuple[str, ...], cwd: str) -> Command:
    """
    Record the attempt before launch so a caught error also prevents skipping.
    """
    commands = _current.get()
    if commands is None or commands.closed:
        raise RuntimeError("cli.run() requires an executing Engtest Test Case")
    arguments = tuple(_excerpt(value, 512) for value in argv[:32])
    if len(argv) > 32:
        arguments += ("...[truncated]",)
    command = Command(arguments, cwd)
    commands.append(command)
    return command


def _environment(overrides: Mapping[str, str | None] | None) -> dict[str, str] | None:
    """
    Apply additions and removals only to the child's inherited environment.
    """
    if overrides is None:
        return None
    values = os.environ.copy()
    for name, value in overrides.items():
        if value is None:
            values.pop(name, None)
        else:
            values[name] = value
    return values


def run(
    executable: str | os.PathLike[str],
    /,
    *args: str,
    cwd: str | os.PathLike[str],
    stdin: str | None = None,
    env: Mapping[str, str | None] | None = None,
    timeout: float = 10,
) -> Result:
    """
    Run a command without a shell and return both streams, including on nonzero exit.
    """
    try:
        if timeout <= 0 or not math.isfinite(timeout):
            raise ValueError("timeout must be positive and finite")
        return _execute((os.fspath(executable), *args), cwd, stdin, env, timeout)
    except Exception as error:  # noqa: BLE001 - Strip sensitive locals before propagating.
        # Engtest snapshots frame locals, including subprocess internals.
        raise error.with_traceback(None) from None
    finally:
        del env, stdin, executable, args


def _wait(child: subprocess.Popen[bytes], timeout: float) -> int | None:
    """
    Stop the process group on POSIX and let Popen reap the child on exit.
    """
    try:
        return child.wait(timeout)
    except BaseException as error:
        if os.name == "posix":
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
        else:
            child.kill()
        if isinstance(error, subprocess.TimeoutExpired):
            return None
        raise


def _execute(
    argv: tuple[str, ...],
    cwd: str | os.PathLike[str],
    stdin: str | None,
    env: Mapping[str, str | None] | None,
    timeout: float,
) -> Result:
    """
    Use files so blocked pipe writes or inherited descriptors cannot delay the timeout.
    """
    command = _record(argv, os.path.abspath(cwd))
    with contextlib.ExitStack() as stack:
        source = subprocess.DEVNULL
        if stdin is not None:
            source = stack.enter_context(tempfile.TemporaryFile())
            source.write(stdin.encode())
            source.seek(0)
        stdout = stack.enter_context(tempfile.TemporaryFile())
        stderr = stack.enter_context(tempfile.TemporaryFile())
        with subprocess.Popen(
            argv,
            cwd=cwd,
            env=_environment(env),
            start_new_session=os.name == "posix",
            stdin=source,
            stdout=stdout,
            stderr=stderr,
        ) as child:
            command.exit_code = _wait(child, timeout)
        stdout.seek(0)
        stderr.seek(0)
        return _result(command, timeout, stdout.read(), stderr.read())


def _result(command: Command, timeout: float, out: bytes, err: bytes) -> Result:
    """
    Save bounded excerpts even when a timeout interrupts the command.
    """
    stdout = out.decode(errors="replace")
    stderr = err.decode(errors="replace")
    command.stdout = _excerpt(stdout)
    command.stderr = _excerpt(stderr)
    if command.exit_code is None:
        command.timed_out = True
        raise subprocess.TimeoutExpired(command.argv, timeout, output=out, stderr=err)
    return Result(command.exit_code, stdout, stderr)
