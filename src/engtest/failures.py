"""
Collect exception snapshots and available assertion details.
"""

import ast
import dataclasses
import functools
import linecache
import sys
import traceback
import types

from engtest.differences import Difference, collection_differences, safe_repr

_UNAVAILABLE = object()


@dataclasses.dataclass(frozen=True)
class AssertionDetails:
    source: str
    expected: str | None = None
    actual: str | None = None
    diff: tuple[Difference, ...] = ()


@dataclasses.dataclass(frozen=True)
class Failure:
    """
    Report data that can cross process boundaries without exception classes.
    """

    name: str
    message: str
    summary_message: str
    location: tuple[str, int | str | None] | None
    traceback: str
    exceptions: list[dict[str, object]]

    @classmethod
    def from_traceback(cls, trace: traceback.TracebackException) -> "Failure":
        filename = getattr(trace, "filename", None)
        location = None
        if filename is not None:
            location = (filename, getattr(trace, "lineno", None))
        elif trace.stack:
            frame = trace.stack[-1]
            location = (frame.filename, frame.lineno)

        message = str(trace)
        return cls(
            _exception_type(trace),
            message,
            getattr(trace, "msg", message),
            location,
            "".join(trace.format()),
            _exception_data(trace),
        )


def snapshot_exception(
    exc: BaseException, traceback_at_raise: types.TracebackType | None = None
) -> traceback.TracebackException:
    """
    Save complete exception stacks and locals without retaining live frames.
    """
    stack = traceback_at_raise if traceback_at_raise is not None else exc.__traceback__
    snapshot = traceback.TracebackException(
        type(exc),
        exc,
        stack,
        limit=sys.maxsize,
        max_group_width=sys.maxsize,
        max_group_depth=sys.maxsize,
    )
    pending = [(snapshot, exc, stack)]
    while pending:
        trace, error, error_stack = pending.pop()
        for summary, (frame, _) in zip(trace.stack, traceback.walk_tb(error_stack)):
            summary.locals = {
                name: safe_repr(value) for name, value in frame.f_locals.copy().items()
            }

        if trace.__cause__ is not None and error.__cause__ is not None:
            pending.append(
                (trace.__cause__, error.__cause__, error.__cause__.__traceback__)
            )
        if trace.__context__ is not None and error.__context__ is not None:
            pending.append(
                (trace.__context__, error.__context__, error.__context__.__traceback__)
            )
        if trace.exceptions is not None and isinstance(error, BaseExceptionGroup):
            pending.extend(
                (child_trace, child, child.__traceback__)
                for child_trace, child in zip(
                    trace.exceptions, error.exceptions, strict=True
                )
            )
    return snapshot


def find_call_site(exc: BaseException, function: object) -> tuple[str, int] | None:
    """
    Locate the invoked test function, including aliases and Parameter Rows.
    """
    if isinstance(function, functools.partial):
        function = function.func
    if not isinstance(function, types.FunctionType):
        return None

    for frame, line in traceback.walk_tb(exc.__traceback__):
        if frame.f_code is function.__code__:
            return frame.f_code.co_filename, line
    return None


def describe_assertion(
    exc: BaseException, snapshot: traceback.TracebackException
) -> AssertionDetails | None:
    """
    Recover the failed assert statement and simple operands without executing it.
    """
    failure = exc.__traceback__
    if not isinstance(exc, AssertionError) or failure is None:
        return None

    while failure.tb_next is not None:
        failure = failure.tb_next

    frame = failure.tb_frame
    source = "".join(linecache.getlines(frame.f_code.co_filename, frame.f_globals))
    assertion = _assertion_at(source, failure.tb_lineno, snapshot.stack[-1].colno)
    if assertion is None:
        return None

    statement = ast.get_source_segment(source, assertion)
    if statement is None:
        return None

    match assertion.test:
        case ast.Compare(left=left, ops=[ast.Eq()], comparators=[right]):
            actual = _operand_value(left, frame)
            expected = _operand_value(right, frame)
            if actual is not _UNAVAILABLE and expected is not _UNAVAILABLE:
                return AssertionDetails(
                    statement,
                    expected=safe_repr(expected),
                    actual=safe_repr(actual),
                    diff=collection_differences(actual, expected),
                )
    return AssertionDetails(statement)


def _assertion_at(source: str, line: int, column: int | None) -> ast.Assert | None:
    """
    Find the assertion covering the failing instruction's source location.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None

    candidates = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assert)
        and node.lineno <= line <= (node.end_lineno or node.lineno)
    ]
    if column is not None:
        position = (line, column)
        candidates = [
            node
            for node in candidates
            if (node.lineno, node.col_offset)
            <= position
            < (node.end_lineno or node.lineno, node.end_col_offset or 0)
        ]
    return candidates[0] if len(candidates) == 1 else None


def _operand_value(node: ast.expr, frame: types.FrameType) -> object:
    if isinstance(node, ast.Name):
        for bindings in (frame.f_locals, frame.f_globals):
            if node.id in bindings:
                return bindings[node.id]
        return _UNAVAILABLE

    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, RecursionError):
        return _UNAVAILABLE


def _exception_type(snapshot: traceback.TracebackException) -> str:
    """
    Return the exception type across supported traceback module versions.
    """
    name = getattr(snapshot, "exc_type_str", None)
    if name:
        return name
    return (
        snapshot.exc_type.__qualname__ if snapshot.exc_type is not None else "Exception"
    )


def _exception_data(trace: traceback.TracebackException) -> list[dict[str, object]]:
    """
    Store the outer exception first and link related exceptions by list index.
    This keeps the JSON readable for long cause chains and exception groups.
    """
    traces = [trace]
    indices = {id(trace): 0}
    records: list[dict[str, object]] = []

    def index_of(other: traceback.TracebackException | None) -> int | None:
        if other is None:
            return None
        if id(other) not in indices:
            indices[id(other)] = len(traces)
            traces.append(other)
        return indices[id(other)]

    for exception in traces:
        records.append(
            {
                "type": _exception_type(exception),
                "message": str(exception),
                "details": "".join(exception.format_exception_only()),
                "frames": [
                    {
                        "file": frame.filename,
                        "line": frame.lineno,
                        "function": frame.name,
                        "source": frame.line,
                        "locals": frame.locals or {},
                    }
                    for frame in exception.stack
                ],
                "cause": index_of(exception.__cause__),
                "context": index_of(exception.__context__),
                "children": [index_of(child) for child in exception.exceptions or ()],
            }
        )
    return records
