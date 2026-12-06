"""
Render the relevant source and context for a failed Test Case.
"""

import linecache
import pathlib
import shlex
import traceback

from rich.cells import cell_len
from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from engtest.events import SourceSpan, TestResult

_CONTROL = {
    code: f"\\x{code:02x}"
    for code in (*range(32), *range(127, 160))
    if code not in (9, 10)
}


def _printable(value: str) -> str:
    return value.translate(_CONTROL)


def _path_label(root: pathlib.Path, filename: str) -> str:
    path = pathlib.Path(filename)
    return (path.relative_to(root) if path.is_relative_to(root) else path).as_posix()


def _location(root: pathlib.Path, frame: traceback.FrameSummary) -> str:
    return f"{_path_label(root, frame.filename)}:{frame.lineno}"


def _exception_reason(failure: traceback.TracebackException) -> str:
    reason = "".join(failure.format_exception_only()).rstrip()
    if failure.exc_type is AssertionError:
        message = reason.removeprefix("AssertionError").removeprefix(": ")
        return "Assertion failed" + (f"\n{message.lstrip()}" if message.strip() else "")
    return reason


def _exception_context(
    failure: traceback.TracebackException, root: pathlib.Path
) -> list[Text]:
    contexts = []
    seen = {id(failure)}
    for _ in range(4):
        cause = failure.__cause__
        if cause is None and not failure.__suppress_context__:
            cause = failure.__context__
        if cause is None or id(cause) in seen:
            break
        seen.add(id(cause))
        failure = cause
        reason = _exception_reason(cause)
        location = f"\n{_location(root, cause.stack[-1])}" if cause.stack else ""
        contexts.append(Text(_printable(f"Caused by {reason}{location}"), style="dim"))
    return contexts


def _source_excerpt(
    frame: traceback.FrameSummary, span: SourceSpan | None, width: int, ascii_only: bool
) -> Table | None:
    if frame.lineno is None:
        return None
    lines = linecache.getlines(frame.filename)
    if not 1 <= frame.lineno <= len(lines):
        return None

    if span is None:
        span = SourceSpan(
            frame.lineno,
            frame.colno,
            frame.end_lineno or frame.lineno,
            frame.end_colno,
        )

    first = max(1, min(frame.lineno, span.line) - 2)
    last = min(len(lines), max(frame.lineno + 1, span.end_line), first + 6)
    code = _printable("".join(lines[first - 1 : last]))
    highlighted = Syntax(code, "python", theme="ansi_dark", tab_size=4).highlight(code)
    source = Table.grid(padding=(0, 1), expand=True)
    source.add_column(justify="right", no_wrap=True)
    source.add_column(no_wrap=True)
    source.add_column(ratio=1, overflow="crop", no_wrap=True)
    divider = "|" if ascii_only else "│"
    code_width = width - len(str(last)) - 3

    for number, line in enumerate(highlighted.split("\n"), first):
        if number > last:
            break
        active = span.line <= number <= span.end_line
        line.expand_tabs(4)
        if active:
            raw = lines[number - 1].rstrip("\r\n")
            data = raw.encode("utf-8")
            prefix = len(raw) - len(raw.lstrip()) if number != span.line else 0
            if number == span.line and span.column is None:
                prefix = len(raw) - len(raw.lstrip())
            elif number == span.line and span.column is not None:
                prefix = len(data[: span.column].decode("utf-8", errors="ignore"))
            end = len(raw)
            if number == span.end_line and span.end_column is not None:
                end = len(data[: span.end_column].decode("utf-8", errors="ignore"))
            before = _printable(raw[:prefix]).expandtabs(4)
            through = _printable(raw[:end]).expandtabs(4)
            start_cell = cell_len(before)
            end_cell = cell_len(through)
            line.stylize("bold underline", len(before), len(through))
            if end_cell > code_width and start_cell > 2:
                # At limited widths, give the failing expression the space
                # otherwise used by the indentation and leading code.
                continuation = "> " if ascii_only else "… "
                line = Text(continuation, style="dim").append(line[len(before) :])
                end_cell -= start_cell - 2
                start_cell = 2
        source.add_row(
            Text(str(number), style="bold red" if active else "dim"),
            Text(divider, style="dim"),
            line,
        )
        if active and end_cell > start_cell:
            marker = " " * start_cell + "^" * (end_cell - start_cell)
            source.add_row("", Text(divider, style="dim"), Text(marker, style="red"))
    return source


def failure_diagnostic(
    result: TestResult,
    root: pathlib.Path,
    *,
    width: int,
    full_traceback: bool,
    ascii_only: bool,
) -> tuple[Group, Text]:
    """
    Lead with the failed expression, and retain context and a rerun command.
    """
    failure = result.failure
    assert failure is not None
    filename, _, name = result.id.rpartition("::")
    mark = "x" if ascii_only else "×"
    header = Table.grid(expand=True, padding=(0, 1))
    header.add_column(ratio=1, overflow="fold")
    header.add_column(justify="right", no_wrap=True)
    header.add_row(
        Text(_printable(f"{mark} {name or result.id}"), style="bold red"),
        Text(f"{result.duration * 1000:.0f}ms", style="dim"),
    )

    body: list[RenderableType] = []
    frame = failure.stack[-1] if failure.stack else None
    if frame is not None:
        body.append(Text(_printable(_location(root, frame)), style="dim"))
    body.extend(("", Text(_printable(_exception_reason(failure)), style="bold red")))
    if frame is not None:
        excerpt = _source_excerpt(frame, result.expression, width - 2, ascii_only)
        if excerpt is not None:
            body.extend(("", excerpt))
        caller = next(
            (
                caller
                for caller in reversed(failure.stack[:-1])
                if _path_label(root, caller.filename) == filename
                and (caller.filename, caller.lineno) != (frame.filename, frame.lineno)
            ),
            None,
        )
        if caller is not None:
            body.extend(
                (
                    "",
                    Text(
                        _printable(f"Called from {_location(root, caller)}"),
                        style="dim",
                    ),
                )
            )

    if result.values is not None:
        values = Table.grid(padding=(0, 2))
        values.add_column(style="dim")
        values.add_column(overflow="fold")
        values.add_row("Expected", Text(result.values.expected))
        values.add_row("Received", Text(result.values.received))
        body.extend(("", values))

    if full_traceback:
        body.extend(("", Text(_printable("".join(failure.format()).rstrip()))))
    else:
        contexts = _exception_context(failure, root)
        if failure.exceptions:
            contexts.extend(
                Text(_printable(_exception_reason(child)), style="dim")
                for child in failure.exceptions[:4]
            )
        if contexts:
            body.extend(("", *contexts))

    for label, output in (
        ("Captured stdout", result.stdout),
        ("Captured stderr", result.stderr),
    ):
        if output is not None:
            excerpt = output.text.rstrip("\n")
            if output.truncated:
                excerpt += "\n[output truncated]"
            body.extend(("", Text(label, style="dim"), Text(_printable(excerpt))))

    target = result.id
    command = shlex.join(
        ["engtest", *(["--"] if target.startswith("-") else []), target]
    )
    body.extend(("", Text("Rerun", style="dim")))
    return Group(header, Padding(Group(*body), (0, 0, 0, 2))), Text(
        f"  {_printable(command)}"
    )
