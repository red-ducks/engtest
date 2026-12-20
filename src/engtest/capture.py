"""
Capture standard streams while running user code.
"""

import contextlib
import dataclasses
import os
import sys
import tempfile
from collections.abc import Generator
from contextvars import ContextVar
from io import StringIO
from typing import BinaryIO, TextIO

from engtest._patch import patch


@dataclasses.dataclass
class CapturedOutput:
    stdout: str = ""
    stderr: str = ""


@contextlib.contextmanager
def capture_output() -> Generator[CapturedOutput]:
    """
    Capture writes to the standard descriptors, preserving Python stream
    objects that imported code may retain for later use.
    """
    output = CapturedOutput()
    stdout, stderr = sys.stdout, sys.stderr
    with tempfile.TemporaryFile() as out_file, tempfile.TemporaryFile() as err_file:
        with (
            _redirect_descriptor(1, stdout, out_file),
            _redirect_descriptor(2, stderr, err_file),
        ):
            yield output
        out_file.seek(0)
        err_file.seek(0)
        output.stdout = out_file.read().decode(stdout.encoding or "utf-8", "surrogateescape")
        output.stderr = err_file.read().decode(stderr.encoding or "utf-8", "surrogateescape")


@contextlib.contextmanager
def _redirect_descriptor(fd: int, stream: TextIO, destination: BinaryIO) -> Generator[None]:
    """
    Flush buffered writes before switching and restoring the descriptor.
    """
    stream.flush()
    backup = os.dup(fd)
    try:
        os.dup2(destination.fileno(), fd)
        try:
            yield
        finally:
            stream.flush()
    finally:
        os.dup2(backup, fd)
        os.close(backup)


@dataclasses.dataclass
class _Recording:
    stdout: StringIO = dataclasses.field(default_factory=StringIO)
    stderr: StringIO = dataclasses.field(default_factory=StringIO)
    started: bool = False


_current: ContextVar[_Recording | None] = ContextVar("engtest_capture", default=None)


@contextlib.contextmanager
def capture_context() -> Generator[None]:
    """
    Limit Python output views to one executing Test Case.
    """
    recording = _Recording()
    token = _current.set(recording)
    try:
        yield
    finally:
        _current.reset(token)
        recording.stdout.close()
        recording.stderr.close()


def _record_writes(stream: TextIO, buffer: StringIO) -> None:
    """
    Copy text while preserving the original stream and descriptor diagnostics.
    """
    original = stream.write
    owner = _current.get()

    def write(text: str, /) -> int:
        """
        Record only text accepted by the stream.
        """
        count = original(text)
        # Nested cases forward through the outer stream. New threads may have no context.
        current = _current.get()
        if not buffer.closed and (current is owner or current is None):
            buffer.write(text[:count])
        return count

    patch(stream).write.set(write)


class Output:
    def __init__(self, recording: _Recording) -> None:
        """
        Start an independent view at the current end of both streams.
        """
        self._owner = recording
        self.clear()

    @property
    def _recording(self) -> _Recording:
        """
        Reject views used outside their original Test Case.
        """
        if self._owner is not _current.get() or self._owner.stdout.closed:
            raise RuntimeError("capture() view belongs to a different or finished Test Case")
        return self._owner

    def clear(self) -> None:
        """
        Exclude earlier text from this view only.
        """
        self._out_start = self._recording.stdout.tell()
        self._err_start = self._recording.stderr.tell()

    @property
    def stdout(self) -> str:
        """
        Return standard output since capture or clear.
        """
        return self._recording.stdout.getvalue()[self._out_start :]

    @property
    def stderr(self) -> str:
        """
        Return standard error since capture or clear.
        """
        return self._recording.stderr.getvalue()[self._err_start :]


def capture() -> Output:
    """
    Start observing Python text writes in the current Test Case.
    """
    recording = _current.get()
    if recording is None or recording.stdout.closed:
        raise RuntimeError("capture() requires an executing Engtest Test Case")
    if not recording.started:
        _record_writes(sys.stdout, recording.stdout)
        _record_writes(sys.stderr, recording.stderr)
        recording.started = True
    return Output(recording)
