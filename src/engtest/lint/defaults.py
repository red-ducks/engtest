"""
Default rules for engtest lint.
"""

import fnmatch
import io
import tokenize
from collections.abc import Iterator
from pathlib import Path

import libcst as cst

from engtest.discovery import TEST_FILE_PATTERN
from engtest.lint import Function, IfHeader, Rule, rule
from engtest.lint._complexity import complexity
from engtest.lint._sections import check_sections
from engtest.lint._source import _Docstring, _Module, is_indented


def _is_test_file(path: str) -> bool:
    """
    Recognize Test Files in any directory.
    """
    return fnmatch.fnmatchcase(Path(path).name, TEST_FILE_PATTERN)


def _is_test(function: Function) -> bool:
    """
    Match module-level test definitions in Test Files in any directory.
    """
    if not function.name.startswith("test_") or not _is_test_file(function.path):
        return False
    return not is_indented(function.source)


def _length_rule(limit: int) -> Rule:
    """
    Bind the project's line limit to its rule.
    """

    @rule
    def function_length(function: Function) -> None:
        """
        Limit a function's physical source lines.
        """
        assert function.line_count <= limit, f"Function has {function.line_count} lines, limit is {limit}"

    return function_length


def _test_body_length_rule(limit: int) -> Rule:
    """
    Bind the project's test body limit to its rule.
    """

    @rule
    def test_body_length(function: Function) -> None:
        """
        Limit the physical lines in a test after its docstring.
        """
        if not _is_test(function):
            return
        lines = function.body_line_count
        assert lines <= limit, f"Test body has {lines} lines, limit is {limit}"

    return test_body_length


def _complexity_rule(limit: int) -> Rule:
    """
    Bind the project's complexity limit to its rule.
    """

    @rule
    def function_complexity(function: Function) -> None:
        """
        Limit the control-flow complexity of each function.
        """
        score = complexity(function.source)
        assert score <= limit, f"Cognitive complexity is {score}, limit is {limit}"

    return function_complexity


function_length = _length_rule(50)
test_body_length = _test_body_length_rule(30)
function_complexity = _complexity_rule(15)


@rule
def single_line_if_header(header: IfHeader) -> None:
    """
    Keep the keyword, condition, and colon on one physical line.
    """
    assert header.line_count == 1, "Keep the if or elif header on one line"


@rule
def no_try_or_else_in_tests(function: Function) -> None:
    """
    Keep try statements and explicit else clauses out of test bodies.
    """
    try_message = "Use expect_error for expected exceptions or move try into a helper"
    _check_test_body(
        function,
        {
            cst.Try: try_message,
            cst.TryStar: try_message,
            cst.Else: "Replace the else clause with a separate test case or an early exit",
        },
    )


@rule
def no_if_in_tests(function: Function) -> None:
    """
    Keep if statements out of test bodies.
    """
    _check_test_body(function, {cst.If: "Split the cases into separate tests or move conditional setup into a helper"})


@rule
def no_loops_in_tests(function: Function) -> None:
    """
    Keep loop statements out of test bodies.
    """
    message = "Use parameter rows, compare collections or move repeated setup into a helper"
    _check_test_body(function, {cst.For: message, cst.While: message})


@rule
def no_compound_assertions(function: Function) -> None:
    """
    Give each expectation in a conjunction its own assertion.
    """
    for node in _test_nodes(function):
        if isinstance(node, cst.Assert) and isinstance(node.test, cst.BooleanOperation):
            assert not isinstance(node.test.operator, cst.And), (
                "Split the conditions joined by and into separate assertions"
            )


@rule
def no_conditional_assertions(function: Function) -> None:
    """
    Keep conditional expressions out of asserted conditions.
    """
    for node in _test_nodes(function):
        if isinstance(node, cst.Assert):
            message = "Use explicit expected values or separate test cases"
            assert not any(isinstance(part, cst.IfExp) for part in _scope_nodes(node.test)), message


def _check_test_body(function: Function, forbidden: dict[type[cst.CSTNode], str]) -> None:
    """
    Report the first forbidden statement in a module-level test.
    """
    for node in _test_nodes(function):
        assert type(node) not in forbidden, forbidden[type(node)]


def _test_nodes(function: Function) -> Iterator[cst.CSTNode]:
    """
    Walk only the body of a module-level test.
    """
    if not _is_test(function):
        return

    definition = cst.parse_module(function.source).body[0]
    assert isinstance(definition, cst.FunctionDef)
    yield from _scope_nodes(definition.body)


def _scope_nodes(node: cst.CSTNode) -> Iterator[cst.CSTNode]:
    """
    Skip nested functions and classes when checking a test.
    """
    if isinstance(node, (cst.FunctionDef, cst.ClassDef)):
        return
    yield node
    for child in node.children:
        yield from _scope_nodes(child)


@rule
def arrange_act_assert(function: Function) -> None:
    """
    Require separate test phases when the test uses them.
    """
    if not _is_test(function):
        return

    blocks = function.blocks
    block_count = len(blocks)
    assert block_count in (1, 2, 3)
    if block_count == 1:
        assert all(_is_assertion(statement) for statement in blocks[0].statements)
        return

    for block in blocks[1:]:
        blank_lines_before = block.blank_lines_before
        assert blank_lines_before == 1
    assert blocks[-1].contains_assertion


def _is_assertion(statement: str) -> bool:
    """
    Recognize a statement beginning with the assert keyword.
    """
    first_token = next(tokenize.generate_tokens(io.StringIO(statement).readline))
    return first_token.string == "assert"


@rule
def function_docstring(function: Function) -> None:
    """
    Require a nonblank docstring at the start of the definition.
    """
    docstring = function.docstring or ""
    assert docstring.strip(), "Function must have a nonblank docstring"


@rule
def test_file_sections(module: _Module) -> None:
    """
    Keep helpers, tests and failure cases in separate ordered sections.
    """
    if _is_test_file(module.path):
        check_sections(module.tree)


@rule
def multiline_docstring(docstring: _Docstring) -> None:
    """
    Keep triple double quotes on their own physical lines.
    """
    literal = docstring.literal
    message = "Put opening and closing triple double quotes on separate lines by themselves"
    assert isinstance(literal, cst.SimpleString), message
    assert docstring.opening_line.strip().lower() == literal.prefix + '"""', message
    assert docstring.closing_line.strip() == '"""', message
