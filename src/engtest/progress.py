"""
Show transient test run progress on interactive terminals.
"""

import contextlib
import dataclasses
import shutil
import sys
import time
from collections.abc import Callable, Generator
from typing import TextIO

from engtest.reporting import use_colour

Progress = Callable[[int, int], None]


@dataclasses.dataclass
class _StatusLine:
    stream: TextIO
    width: int = 0

    def draw(self, message: str, short: str = "") -> None:
        """
        Overwrite the previous message without wrapping into the next line.
        """
        limit = shutil.get_terminal_size().columns - 1
        line = message if len(message) <= limit else short
        if len(line) > limit:
            line = "..."[:limit]
        print(line.ljust(min(self.width, limit)), file=self.stream, end="\r", flush=True)
        self.width = len(line)

    def running(self, completed: int, total: int) -> None:
        """
        Keep the count visible even when the full message would wrap.
        """
        count = f"{completed}/{total}"
        self.draw(f"Running tests {count}", count)


@contextlib.contextmanager
def run_progress() -> Generator[Progress | None]:
    """
    Show Discovery until the runner reports its assigned Test Case count.
    """
    stream = sys.stderr
    if not use_colour(sys.stdout) or not use_colour(stream):
        yield None
        return

    line = _StatusLine(stream)
    next_update = 0.0
    pending: tuple[int, int] | None = None

    def update(completed: int, total: int) -> None:
        """
        Show how many Test Results the runner has received.
        """
        nonlocal next_update, pending
        now = time.monotonic()
        if 0 < completed < total and now < next_update:
            pending = (completed, total)
            return
        next_update = now + 0.1
        pending = None
        line.running(completed, total)

    try:
        line.draw("Discovering and selecting tests...", "Discovering")
        yield update
        if pending is not None:
            line.running(*pending)
    finally:
        line.draw("")
