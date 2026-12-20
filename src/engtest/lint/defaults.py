"""
Default rules for engtest lint.
"""

import fnmatch
import io
import tokenize
from pathlib import Path

import libcst as cst

from engtest.discovery import TEST_FILE_PATTERN
from engtest.lint import Function, IfHeader, Rule, rule
from engtest.lint._complexity import complexity


def _is_test(function: Function) -> bool:
    """
    Match module-level test definitions in Test Files in any directory.
    """
    if not function.name.startswith("test_") or not fnmatch.fnmatchcase(Path(function.path).name, TEST_FILE_PATTERN):
        return False
    source = function.source
    indent = source[: len(source) - len(source.lstrip(" \t\f"))]
    # A form feed resets indentation on the declaration's first line.
    return not indent.rpartition("\f")[2]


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
    if not _is_test(function):
        return

    definition = cst.parse_module(function.source).body[0]
    assert isinstance(definition, cst.FunctionDef)
    message = _test_control_flow_violation(definition.body)
    assert message is None, message


def _test_control_flow_violation(node: cst.CSTNode) -> str | None:
    """
    Find the first disallowed statement within the current function scope.
    """
    match node:
        case cst.FunctionDef() | cst.ClassDef():
            return None
        case cst.Try() | cst.TryStar():
            return "Use expect_error for expected exceptions or move try into a helper"
        case cst.Else():
            return "Replace the else clause with a separate test case or an early exit"

    for child in node.children:
        message = _test_control_flow_violation(child)
        if message is not None:
            return message
    return None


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
