"""
Capture standard streams while running user code.
"""

import contextlib
import dataclasses
import os
import sys
import tempfile
from collections.abc import Generator
from typing import BinaryIO, TextIO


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
        output.stdout = out_file.read().decode(
            stdout.encoding or "utf-8", "surrogateescape"
        )
        output.stderr = err_file.read().decode(
            stderr.encoding or "utf-8", "surrogateescape"
        )


@contextlib.contextmanager
def _redirect_descriptor(
    fd: int, stream: TextIO, destination: BinaryIO
) -> Generator[None]:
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
