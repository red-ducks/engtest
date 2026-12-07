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


@dataclasses.dataclass(frozen=True)
class AssertionDetails:
    source: str
    expected: str | None = None
    actual: str | None = None


def snapshot_exception(exc: BaseException) -> traceback.TracebackException:
    """
    Save complete exception stacks and locals without retaining live frames.
    """
    snapshot = traceback.TracebackException.from_exception(
        exc, limit=sys.maxsize, max_group_width=sys.maxsize, max_group_depth=sys.maxsize
    )
    pending = [(snapshot, exc)]
    while pending:
        trace, error = pending.pop()
        for summary, (frame, _) in zip(
            trace.stack, traceback.walk_tb(error.__traceback__)
        ):
            summary.locals = {
                name: _safe_repr(value) for name, value in frame.f_locals.copy().items()
            }

        if trace.__cause__ is not None and error.__cause__ is not None:
            pending.append((trace.__cause__, error.__cause__))
        if trace.__context__ is not None and error.__context__ is not None:
            pending.append((trace.__context__, error.__context__))
        if trace.exceptions is not None and isinstance(error, BaseExceptionGroup):
            pending.extend(zip(trace.exceptions, error.exceptions, strict=True))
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
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None

    column = snapshot.stack[-1].colno
    matches = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assert)
        and node.lineno <= failure.tb_lineno <= (node.end_lineno or node.lineno)
        and (
            column is None
            or (node.lineno, node.col_offset)
            <= (failure.tb_lineno, column)
            < (node.end_lineno or node.lineno, node.end_col_offset or 0)
        )
    ]
    if len(matches) != 1:
        return None

    assertion = matches[0]
    statement = ast.get_source_segment(source, assertion)
    if statement is None:
        return None

    comparison = assertion.test
    if (
        isinstance(comparison, ast.Compare)
        and len(comparison.ops) == 1
        and isinstance(comparison.ops[0], ast.Eq)
    ):
        actual = _operand_repr(comparison.left, frame)
        expected = _operand_repr(comparison.comparators[0], frame)
        if actual is not None and expected is not None:
            return AssertionDetails(statement, expected=expected, actual=actual)
    return AssertionDetails(statement)


def _operand_repr(node: ast.expr, frame: types.FrameType) -> str | None:
    if isinstance(node, ast.Name):
        for bindings in (frame.f_locals, frame.f_globals):
            if node.id in bindings:
                return _safe_repr(bindings[node.id])
        return None

    try:
        value = ast.literal_eval(node)
    except (ValueError, SyntaxError, RecursionError):
        return None
    return _safe_repr(value)


def _safe_repr(value: object) -> str:
    try:
        return repr(value)
    except (Exception, SystemExit):  # noqa: BLE001 - Diagnostics must survive broken repr.
        return f"<unavailable repr for {type(value).__name__}>"


def exception_type(snapshot: traceback.TracebackException) -> str:
    """
    Return the exception type across supported traceback module versions.
    """
    name = getattr(snapshot, "exc_type_str", None)
    if name:
        return name
    return (
        snapshot.exc_type.__qualname__ if snapshot.exc_type is not None else "Exception"
    )
