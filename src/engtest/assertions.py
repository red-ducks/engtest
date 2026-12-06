"""
Recover diagnostic details for ordinary Python assert statements.
"""

import ast
import inspect
import reprlib
import tokenize
import traceback
import types

from engtest.events import AssertionValues, SourceSpan

_MISSING = object()
_SCALARS = (type(None), bool, int, float, complex, str, bytes)


def inspect_assertion(
    error: AssertionError, frame: traceback.FrameSummary
) -> tuple[SourceSpan | None, AssertionValues | None]:
    """
    Find the asserted expression and recover values from simple comparisons.

    Read existing values only. Re-running expressions could produce different
    results or cause side effects.
    """
    outer = error.__traceback__
    if outer is None:
        return None, None
    tb = outer
    while tb.tb_next is not None:
        tb = tb.tb_next

    try:
        with tokenize.open(frame.filename) as source:
            tree = ast.parse(source.read(), filename=frame.filename)
    except (OSError, SyntaxError, UnicodeError, ValueError):
        return None, None

    point = (frame.lineno or tb.tb_lineno, frame.colno or 0)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        start = (node.lineno, node.col_offset)
        end = (node.end_lineno or node.lineno, node.end_col_offset or 0)
        if start <= point < end or (
            frame.colno is None and start[0] <= point[0] <= end[0]
        ):
            expression = node.test
            span = SourceSpan(
                expression.lineno,
                expression.col_offset,
                expression.end_lineno or expression.lineno,
                expression.end_col_offset or expression.col_offset + 1,
            )
            # The assertion's locals can change while its exception unwinds
            # through a caller, a handler, a finally clause or a context manager.
            values = None
            if (
                outer.tb_next is tb
                and tb.tb_frame.f_code.co_flags & inspect.CO_OPTIMIZED
                and not _may_unwind_through_cleanup(tree, node)
            ):
                values = _comparison(node, tb.tb_frame)
            return span, values
    return None, None


def _may_unwind_through_cleanup(tree: ast.Module, assertion: ast.Assert) -> bool:
    return any(
        isinstance(node, (ast.Try, ast.TryStar, ast.With, ast.AsyncWith))
        and node.lineno <= assertion.lineno <= (node.end_lineno or node.lineno)
        for node in ast.walk(tree)
    )


def _comparison(node: ast.Assert, frame: types.FrameType) -> AssertionValues | None:
    expression = node.test
    if (
        not isinstance(expression, ast.Compare)
        or len(expression.ops) != 1
        or not isinstance(expression.ops[0], ast.Eq)
        or (node.msg is not None and not isinstance(node.msg, ast.Constant))
    ):
        return None

    left, right = expression.left, expression.comparators[0]
    received = _value(left, frame)
    expected = _value(right, frame)
    if isinstance(left, ast.Constant) and not isinstance(right, ast.Constant):
        received, expected = expected, received
    if not all(
        any(type(value) is kind for kind in _SCALARS) for value in (received, expected)
    ):
        return None
    if received == expected:
        return None
    return AssertionValues(reprlib.repr(expected), reprlib.repr(received))


def _value(node: ast.expr, frame: types.FrameType) -> object:
    if isinstance(node, ast.Name):
        return frame.f_locals.get(node.id, frame.f_globals.get(node.id, _MISSING))
    if isinstance(node, ast.Attribute):
        owner = _value(node.value, frame)
        owner_type = type(owner)
        # inspect.getattr_static traverses the class dictionaries. A custom
        # metaclass could run user code during those lookups.
        if type(owner_type) is not type:
            return _MISSING
        getter = inspect.getattr_static(owner_type, "__getattribute__")
        if (
            getter is object.__getattribute__
            or getter is types.SimpleNamespace.__getattribute__
        ):
            return inspect.getattr_static(owner, node.attr, _MISSING)
    if isinstance(node, (ast.Constant, ast.UnaryOp)):
        try:
            return ast.literal_eval(node)
        except (ValueError, TypeError):
            pass
    return _MISSING
