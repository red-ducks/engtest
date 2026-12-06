"""
Render Run Events as a compact terminal report.
"""

import collections
import dataclasses
import math
import os
import pathlib
import sys
import threading
from typing import Self, TextIO, cast

from rich.console import Console, Group, RenderableType
from rich.constrain import Constrain
from rich.live import Live
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from engtest.diagnostics import failure_diagnostic
from engtest.discovery import DiscoveryError
from engtest.events import RunEvent, RunFinished, RunStarted, TestResult

_MAX_WIDTH = 88
_MAX_LIVE_GROUPS = 12


@dataclasses.dataclass
class _TestGroup:
    total: int = 0
    passed: int = 0
    failed: int = 0
    durations: list[float] = dataclasses.field(default_factory=list)


class _TerminalOutput:
    """
    Keep the original output stream and tolerate unencodable report text.
    """

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream
        self.encoding = stream.encoding or "utf-8"

    def __getattr__(self, name: str) -> object:
        return getattr(self._stream, name)

    def write(self, text: str) -> int:
        try:
            return self._stream.write(text)
        except UnicodeEncodeError:
            return self._stream.write(
                text.encode(self.encoding, errors="backslashreplace").decode(
                    self.encoding
                )
            )


def _group_name(test_id: str) -> str:
    path = pathlib.PurePosixPath(test_id.rsplit("::", 1)[0])
    return path.parent.as_posix()


def _directory_label(name: str) -> str:
    # Make paths with significant whitespace distinguishable even when wrapped.
    return "/".join(
        part
        if part.isprintable()
        and part == part.strip()
        and "  " not in part
        and "\\" not in part
        else part.encode("unicode_escape").decode("ascii").replace(" ", r"\x20")
        for part in name.split("/")
    )


def _count(count: int, label: str, style: str = "") -> Text:
    return Text(f"{count} {label}", style=style)


class TerminalReporter:
    """
    Accept Run Events and render them to the stream supplied at construction.

    Start and finish on the calling thread. Test Results can arrive from
    multiple threads between those events.
    """

    def __init__(
        self, output: TextIO, root: pathlib.Path, *, full_traceback: bool = False
    ) -> None:
        self._console = Console(
            file=cast(TextIO, _TerminalOutput(output)),
            force_terminal=None if output.isatty() else False,
            no_color="NO_COLOR" in os.environ,
            highlight=False,
            markup=False,
        )
        self._root = root
        self._full_traceback = full_traceback
        self._lock = threading.Lock()
        self._started: RunStarted | None = None
        self._live: Live | None = None
        self._groups: dict[str, _TestGroup] = {}
        self._failures: list[TestResult] = []
        self._ascii = self._console.options.ascii_only

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        if self._live is not None:
            self._live.stop()
            self._live = None

    def consume(self, event: RunEvent) -> None:
        """
        Handle a lifecycle event or record a Test Result.
        """
        if isinstance(event, RunStarted):
            self._start(event)
        elif isinstance(event, TestResult):
            with self._lock:
                group = self._groups[_group_name(event.id)]
                group.durations.append(event.duration)
                if event.failure is None:
                    group.passed += 1
                else:
                    group.failed += 1
                    self._failures.append(event)
        else:
            self._finish(event)

    def _start(self, event: RunStarted) -> None:
        self._started = event
        counts = collections.Counter(map(_group_name, event.test_ids))
        self._groups = {name: _TestGroup(total=counts[name]) for name in sorted(counts)}
        self._failures.clear()
        if (
            self._groups
            and self._console.is_terminal
            and not self._console.is_dumb_terminal
        ):
            self._live = Live(
                console=self._console,
                get_renderable=self._live_overview,
                refresh_per_second=8,
                transient=True,
                redirect_stdout=False,
                redirect_stderr=False,
                vertical_overflow="crop",
            )
            self._live.start(refresh=True)

    def _live_overview(self) -> RenderableType:
        with self._lock:
            return Constrain(self._overview(), self._width)

    def _finish(self, event: RunFinished) -> None:
        if self._live is not None:
            self._live.stop()
            self._live = None
        self._console.print(self._overview(event), width=self._width)
        for failure in sorted(self._failures, key=lambda result: result.id):
            diagnostic, rerun = failure_diagnostic(
                failure,
                self._root,
                width=self._width,
                full_traceback=self._full_traceback,
                ascii_only=self._ascii,
            )
            self._console.line()
            self._console.print(diagnostic, width=self._width)
            # Let the terminal wrap a long command visually so copying it
            # still produces one shell command.
            self._console.print(rerun, soft_wrap=True)
        if self._failures and not self._full_traceback:
            self._console.line()
            self._console.print(
                Text("Use --full-traceback for full tracebacks.", style="dim")
            )

    @property
    def _width(self) -> int:
        return min(_MAX_WIDTH, self._console.width)

    def _pair(self, left: Text, right: Text) -> Table:
        row = Table.grid(expand=True, padding=(0, 1))
        row.add_column(ratio=1)
        row.add_column(justify="right", no_wrap=True)
        row.add_row(left, right)
        return row

    def _overview(self, finished: RunFinished | None = None) -> Group:
        assert self._started is not None
        width = self._width
        narrow = width < 47
        mark = "*" if self._ascii else "◆"
        header = Text(f"{mark} TEST", style="bold")
        if not narrow:
            version = sys.version_info
            details = f"Python {version.major}.{version.minor}"
            if self._started.workers > 1:
                details += f" · {self._started.workers} workers"
            header_row = self._pair(header, Text(details, style="dim"))
        else:
            header_row = header

        rule = Rule(style="dim", characters="-" if self._ascii else "─")
        passed = sum(group.passed for group in self._groups.values())
        failed = len(self._failures)
        errors = self._started.discovery_errors
        counts = []
        if failed:
            counts.append(_count(failed, "failed", "bold red"))
        if passed:
            counts.append(_count(passed, "passed", "green"))
        if errors:
            label = "discovery error" if errors == 1 else "discovery errors"
            counts.append(_count(errors, label, "red"))
        if not counts:
            if self._groups:
                counts.append(Text("Running tests", style="dim"))
            else:
                target = self._started.target
                counts.append(
                    Text(f"No tests found for {target}" if target else "No tests found")
                )
        summary = Text(" / " if self._ascii else " · ", style="dim").join(counts)
        if finished is not None:
            timing = f"{finished.duration:.2f}s"
        else:
            timing = f"{passed + failed}/{len(self._started.test_ids)} done"
        metrics = Text(timing, style="dim")
        if summary.cell_len + metrics.cell_len + 1 > width:
            summary_row = Group(summary, Text(timing, style="dim", justify="right"))
        else:
            summary_row = self._pair(summary, metrics)

        ordered = list(self._groups)
        live = finished is None
        selected = ordered
        if live:
            row_height = 2 if narrow else 1
            # Reserve room for wrapped headings, the hidden-group notice,
            # the summary, and the terminal cursor.
            fixed = Group(
                header_row, rule, self._hidden_groups(len(ordered)), rule, summary_row
            )
            fixed_height = len(
                self._console.render_lines(
                    fixed, self._console.options.update_width(width), pad=False
                )
            )
            limit = max(
                0,
                min(
                    _MAX_LIVE_GROUPS,
                    (self._console.height - fixed_height - 1) // row_height,
                ),
            )
            selected = sorted(
                sorted(ordered, key=lambda name: not self._groups[name].failed)[:limit]
            )
        renderables: list[RenderableType] = [header_row, rule]
        if selected:
            renderables.append(self._group_rows(selected, narrow, live))
        hidden = len(ordered) - len(selected)
        if hidden:
            renderables.append(self._hidden_groups(hidden))
        if self._groups:
            renderables.append(rule)
        renderables.append(summary_row)
        if finished is not None and (failed or errors):
            renderables.append(Text(f"Seed: {self._started.seed}", style="dim"))
        return Group(*renderables)

    def _hidden_groups(self, count: int) -> Text:
        label = "group" if count == 1 else "groups"
        ellipsis = "..." if self._ascii else "…"
        return Text(f"  {ellipsis} {count} more {label}", style="dim")

    def _group_rows(
        self, selected: list[str], narrow: bool, live: bool
    ) -> RenderableType:
        rows = Table.grid(expand=True, padding=(0, 1))
        overflow = "fold"
        if live:
            overflow = "crop" if self._ascii else "ellipsis"
        rows.add_column(no_wrap=True)
        rows.add_column(ratio=1, overflow=overflow, no_wrap=live)
        rows.add_column(justify="right", min_width=8, no_wrap=True)
        rows.add_column(justify="right", min_width=9, no_wrap=True)
        rows.add_column(justify="right", min_width=6, no_wrap=True)

        width = self._width
        compact_rows = []
        for name in selected:
            group = self._groups[name]
            complete = group.passed + group.failed == group.total
            if group.failed:
                mark = Text("x" if self._ascii else "×", style="bold red")
            elif complete:
                mark = Text("+" if self._ascii else "✓", style="green")
            else:
                mark = Text("." if self._ascii else "·", style="dim")

            label = Text(_directory_label(name), style="bold" if group.failed else "")
            failed = _count(group.failed, "failed", "red") if group.failed else Text()
            passed = _count(group.passed, "passed", "green") if group.passed else Text()
            elapsed = (
                Text(f"{math.fsum(group.durations) * 1000:.0f}ms", style="dim")
                if group.durations
                else Text()
            )
            progress = f"{group.passed + group.failed}/{group.total}"
            if narrow:
                heading = Table.grid(expand=True, padding=(0, 1))
                heading.add_column(no_wrap=True)
                heading.add_column(ratio=1, overflow=overflow, no_wrap=live)
                counts = Text("  ").join(count for count in (failed, passed) if count)
                # Leave at least two display cells for a wide path character.
                if width >= elapsed.cell_len + 5:
                    heading.add_column(justify="right", no_wrap=True)
                    heading.add_row(mark, label, elapsed)
                else:
                    heading.add_row(mark, label)
                    if elapsed:
                        counts.append("  ").append(elapsed)
                compact_rows.append(heading)
                if not complete:
                    if counts:
                        counts.append("  ")
                    counts.append(progress, style="dim")
                compact_rows.append(
                    Text("  ", overflow=overflow, no_wrap=live).append(counts)
                )
            else:
                if not complete:
                    label.append(f"  {progress}", style="dim")
                rows.add_row(mark, label, failed, passed, elapsed)
        return Group(*compact_rows) if narrow else rows


def report_discovery_errors(errors: list[DiscoveryError], output: TextIO) -> None:
    """
    Keep discovery errors and their tracebacks on stderr.
    """
    for error in errors:
        print(f"ERROR {error.path}: {error.message}", file=output)
        if error.traceback is not None:
            print("".join(error.traceback.format()), end="", file=output)
