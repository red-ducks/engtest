"""
Check the grouping of top-level definitions in Test Files.
"""

from collections.abc import Iterator, Sequence

import libcst as cst

_HELPERS = "# --- Helpers ---"
_TESTS = "# --- Tests ---"
_FAILURES = "# --- Failures ---"
_ORDER = (_HELPERS, _TESTS, _FAILURES)


def _headings(lines: Sequence[cst.EmptyLine]) -> Iterator[str]:
    """
    Match standalone headings only at the module margin.
    """
    for line in lines:
        if not line.whitespace.value and line.comment and line.comment.value in _ORDER:
            yield line.comment.value


def _entries(module: cst.Module) -> Iterator[str | cst.FunctionDef]:
    """
    Read headings before statements, including decorators, and after the last statement.
    """
    yield from _headings(module.header)
    for statement in module.body:
        yield from _headings(statement.leading_lines)
        if isinstance(statement, cst.FunctionDef):
            _check_decorators(statement)
            yield statement
    yield from _headings(module.footer)


def _check_decorators(function: cst.FunctionDef) -> None:
    """
    Keep each heading before the complete decorated definition.
    """
    lines = [line for decorator in function.decorators for line in decorator.leading_lines]
    lines.extend(function.lines_after_decorators)
    heading = next(_headings(lines), None)
    assert heading is None, f"Move {heading} before decorators on {function.name.value}"


def _expects_error(node: cst.CSTNode) -> bool:
    """
    Find direct or engtest-qualified calls in the test's own scope.
    """
    if isinstance(node, (cst.FunctionDef, cst.ClassDef, cst.Lambda)):
        return False
    match node:
        case cst.Call(func=cst.Name(value="expect_error")):
            return True
        case cst.Call(func=cst.Attribute(value=cst.Name(value="engtest"), attr=cst.Name(value="expect_error"))):
            return True
    return any(_expects_error(child) for child in node.children)


def check_sections(module: cst.Module) -> None:
    """
    Check functions against their containing section.
    """
    groups: dict[str, list[cst.FunctionDef]] = {"": []}
    section = ""
    for entry in _entries(module):
        if isinstance(entry, str):
            assert entry not in groups, f"Repeated {entry}"
            assert not section or _ORDER.index(entry) > _ORDER.index(section), f"Misplaced {entry}"
            section = entry
            groups[section] = []
            continue
        groups[section].append(entry)

    for section, functions in groups.items():
        assert not section or functions, f"Remove empty {section}"
        for function in functions:
            _check_function(function, section, has_headings=len(groups) > 1)
    assert groups.keys() != {"", _TESTS}, f"Omit {_TESTS} for ordinary tests alone"


def _check_function(function: cst.FunctionDef, section: str, *, has_headings: bool) -> None:
    """
    Allow the author to group additional failure cases with expected exceptions.
    """
    name = function.name.value
    if not name.startswith("test_"):
        assert section == _HELPERS, f"Place {name} under {_HELPERS}"
    elif _expects_error(function.body):
        assert section == _FAILURES, f"Place {name} under {_FAILURES}"
    elif has_headings:
        assert section in (_TESTS, _FAILURES), f"Place {name} under {_TESTS}"
