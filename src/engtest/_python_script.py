"""
Run one opted-in script under Coverage.py without enabling descendant tracing.
"""

import atexit
import contextlib
import inspect
import os
import pathlib
import runpy
import sys
import threading

from coverage import Coverage

_UNSAFE = {
    "subprocess.Popen",
    "os.system",
    "os.fork",
    "os.forkpty",
    "os.posix_spawn",
    "os.spawn",
    "os.exec",
    "sys.settrace",
    "ctypes.dlopen",
    "ctypes.dlsym",
}
_observing = False
_uncertain = False


def _observe(event: str, args: tuple[object, ...]) -> None:
    """
    Reject lost tracing and known launches, even from an exit handler.
    """
    global _observing, _uncertain
    if event == "engtest.check":
        _observing = True
    if event in _UNSAFE:
        _uncertain = True


def _finish(cov: Coverage, trace: object, directory: pathlib.Path, pid: int) -> None:
    """
    Publish only after a clean shutdown of the original tracer in the original process.
    """
    if not _observing or _uncertain or os.getpid() != pid:
        return
    if Coverage.current() is not cov or sys.gettrace() is not trace:
        return
    with contextlib.suppress(Exception):
        cov.stop()
        cov.save()
        (directory / "data").replace(directory / str(pid))


def _start(directory: pathlib.Path, root: str) -> None:
    """
    Use a private cache to avoid stale timestamp bytecode on same-size edits.
    """
    sys.pycache_prefix = str(directory / "cache")
    if sys.gettrace() or Coverage.current():
        return
    cov = Coverage(
        config_file=False,
        data_file=str(directory / "data"),
        source_dirs=[root],
        omit=["*/site-packages/*", "*/dist-packages/*"],
        branch=True,
    )
    cov.set_option("run:core", "ctrace")
    cov.start()
    trace = sys.gettrace()
    threading.settrace(None)
    if trace is not None and not inspect.ismethod(trace):
        sys.addaudithook(_observe)
        sys.audit("engtest.check")  # An existing hook can silently veto registration.
        atexit.register(_finish, cov, trace, directory, os.getpid())


def _main() -> None:
    """
    Leave the script its arguments and import directory, including for sibling imports.
    """
    _, directory, root, *args = sys.argv
    sys.argv = args
    sys.orig_argv = [sys.executable, *sys.argv]
    with contextlib.suppress(Exception):
        _start(pathlib.Path(directory), root)
    if not sys.flags.safe_path:
        sys.path[0] = str(pathlib.Path(sys.argv[0]).resolve().parent)
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    _main()
