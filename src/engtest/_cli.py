"""
Exercise command-line applications from Test Cases.
"""

import contextlib
import dataclasses
import functools
import io
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Generator, Mapping, MutableMapping
from contextvars import ContextVar
from typing import Literal

from engtest.capture import capture_context


@dataclasses.dataclass(frozen=True)
class Result:
    exit_code: int
    stdout: str = dataclasses.field(repr=False)
    stderr: str = dataclasses.field(repr=False)


@dataclasses.dataclass(repr=False)
class Command:
    argv: tuple[str, ...]
    cwd: str
    kind: Literal["run", "invoke"]
    exit_code: int | None = None
    timed_out: bool = False
    stdout: str = ""
    stderr: str = ""


class _History(deque[Command]):
    closed = False
    used_subprocess = False


_current: ContextVar[_History | None] = ContextVar("engtest_commands", default=None)


@contextlib.contextmanager
def command_context() -> Generator[_History]:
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


def _record(kind: Literal["run", "invoke"], argv: tuple[str, ...], cwd: str) -> Command:
    """
    Track subprocess attempts even after their diagnostics leave the bounded history.
    """
    commands = _current.get()
    if commands is None or commands.closed:
        raise RuntimeError(f"cli.{kind}() requires an executing Engtest Test Case")
    arguments = tuple(_excerpt(value, 512) for value in argv[:32])
    if len(argv) > 32:
        arguments += ("...[truncated]",)
    if kind == "run":
        commands.used_subprocess = True
    command = Command(arguments, cwd, kind)
    commands.append(command)
    return command


def _environment(overrides: Mapping[str, str | None] | None) -> dict[str, str] | None:
    """
    Apply additions and removals only to the child's inherited environment.
    """
    if overrides is None:
        return None
    values = os.environ.copy()
    _apply_environment(values, overrides)
    return values


def _apply_environment(values: MutableMapping[str, str], overrides: Mapping[str, str | None]) -> None:
    """
    Set or remove named variables.
    """
    for name, value in overrides.items():
        if value is None:
            values.pop(name, None)
        else:
            values[name] = value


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
    command = _record("run", argv, os.path.abspath(cwd))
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


class _Output(io.StringIO):
    exit_message = ""

    def close(self) -> None:
        """
        Preserve output even if the entry point closes its stream.
        """
        if not self.closed:
            self._saved = self.getvalue()
        super().close()

    def text(self) -> str:
        """
        Read the text regardless of who closed the stream.
        """
        output = self._saved if self.closed else self.getvalue()
        return output + self.exit_message


def invoke(
    main: Callable[[], int | None],
    /,
    *args: str,
    cwd: str | os.PathLike[str],
    stdin: str | None = None,
    env: Mapping[str, str | None] | None = None,
    prog: str | None = None,
) -> Result:
    """
    Call a console entry point with temporary argv, working directory and text streams.
    """
    stdout, stderr = _Output(), _Output()
    previous = sys.argv, sys.stdin, sys.stdout, sys.stderr
    command = None
    try:
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("cli.invoke() requires the main thread")
        name = prog if prog is not None else getattr(main, "__name__", type(main).__name__)
        args = (name, *args)
        command = _record("invoke", args, os.path.abspath(cwd))
        with contextlib.chdir(cwd), _temporary_environment(env), capture_context(), _watch_children():
            sys.argv, sys.stdin, sys.stdout, sys.stderr = list(args), io.StringIO(stdin), stdout, stderr
            command.exit_code = _call(main, stderr)
    finally:
        del env, stdin, args
        if command is not None:
            sys.argv, sys.stdin, sys.stdout, sys.stderr = previous
            command.stdout = _excerpt(stdout.text())
            command.stderr = _excerpt(stderr.text())
    return Result(command.exit_code, stdout.text(), stderr.text())


@contextlib.contextmanager
def _temporary_environment(overrides: Mapping[str, str | None] | None) -> Generator[None]:
    """
    Undo overrides and changes made by the entry point, keeping the original mapping.
    """
    with contextlib.ExitStack() as cleanup:
        cleanup.callback(_restore_environment, os.environ, os.environ.copy())
        try:
            _apply_environment(os.environ, overrides or {})
        except Exception as error:  # noqa: BLE001 - Keep the environment out of failure locals.
            raise error.with_traceback(None) from None
        finally:
            del overrides
        yield


def _restore_environment(original: os._Environ[str], before: dict[str, str]) -> None:
    """
    Restore the original mapping in place without rewriting unchanged variables.
    """
    os.environ = original  # noqa: B003 - Restore the binding if the CLI replaced it.
    for key in original.keys() - before.keys():
        del original[key]
    for key, value in before.items():
        if original.get(key) != value:
            original[key] = value


def _call(main: Callable[[], int | None], stderr: _Output) -> int:
    """
    Interpret normal returns and SystemExit like a console entry point.
    """
    try:
        code = main()
    except SystemExit as exit_error:
        code = exit_error.code
        if code is not None and not isinstance(code, int):
            stderr.exit_message = f"{code}\n"
            return 1
    if code is None:
        return 0
    if not isinstance(code, int):
        raise TypeError("cli.invoke() expects an entry point returning int or None")
    return int(code)


# A CLI may launch a child from a fresh Context. Invocations own the whole worker.
_invocation: _History | None = None


@functools.cache
def _install_child_observer() -> None:
    """
    Install one audit hook per worker, only when an entry point runs in process.
    """
    sys.addaudithook(_observe_child)


def _observe_child(event: str, args: tuple[object, ...]) -> None:
    """
    Mark unobserved launches without retaining their arguments or environment.
    """
    if event in {"subprocess.Popen", "os.system", "os.fork", "os.forkpty", "os.posix_spawn", "os.spawn"}:
        commands = _invocation
        if commands is not None:
            commands.used_subprocess = True


@contextlib.contextmanager
def _watch_children() -> Generator[None]:
    """
    Attribute child attempts only during the invocation.
    """
    global _invocation
    _install_child_observer()
    previous, _invocation = _invocation, _current.get()
    try:
        yield
    finally:
        _invocation = previous
