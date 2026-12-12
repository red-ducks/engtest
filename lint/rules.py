"""
Lint rules for engtest's own suite.
"""

import io
import tokenize
from collections.abc import Collection, Iterator
from pathlib import Path

import libcst as cst
from libcst import matchers
from libcst.metadata import (
    Assignment,
    BaseAssignment,
    MetadataWrapper,
    ParentNodeProvider,
    ScopeProvider,
)

from engtest.lint import Function, IfHeader, rule


@rule
def function_length(function: Function) -> None:
    """
    Limit a function to 50 physical source lines.
    """
    assert function.line_count <= 50, f"Function has {function.line_count} lines, limit is 50"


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
    path = Path(function.path)
    if not path.parts or path.parts[0] not in {"tests", "integration"}:
        return
    if not path.match("test_*.py") or not function.name.startswith("test_"):
        return

    source = function.source
    indent = source[: len(source) - len(source.lstrip(" \t\f"))]
    # A form feed resets indentation on the declaration's first line.
    _, _, effective_indent = indent.rpartition("\f")
    if effective_indent:
        return

    definition = cst.parse_module(source).body[0]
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
    parts = Path(function.path).parts
    in_suite = parts[:1] == ("tests",) or parts[:2] == ("integration", "cli")
    if function.path != "<string>" and not in_suite:
        return
    if not function.name.startswith("test_"):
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
def managed_tempdir(function: Function) -> None:
    """
    Reserve the obsolete temporary project helper name in Test Files.
    """
    path = Path(function.path)
    if not path.match("test_*.py"):
        return
    if path.parts[:1] != ("tests",) and path.parts[:2] != ("integration", "cli"):
        return

    tokens = tokenize.generate_tokens(io.StringIO(function.source).readline)
    assert not any(token.type == tokenize.NAME and token.string == "temporary_project" for token in tokens), (
        "Use data.tempdir() or data.tempdir(template) for a disposable test project"
    )


@rule
def cli_exit_code_message(function: Function) -> None:
    """
    Require diagnostic messages on direct CLI exit-code checks.

    CLI tests import helpers at module scope. The lint source view contains
    only the test function, so an unshadowed call uses that suite convention.
    """
    if Path(function.path).parts[:2] != ("integration", "cli"):
        return
    if not function.name.startswith("test_") or function.source.startswith((" ", "\t")):
        return

    module = cst.parse_module(function.source)
    definition = module.body[0]
    assert isinstance(definition, cst.FunctionDef)
    wrapper = MetadataWrapper(module, unsafe_skip_copy=True)
    for statement in _immediate_statements(definition.body):
        if not isinstance(statement, cst.Assert) or statement.msg is not None:
            continue
        comparison = statement.test
        if not isinstance(comparison, cst.Comparison):
            continue
        operands = (
            comparison.left,
            *(item.comparator for item in comparison.comparisons),
        )
        for operand in operands:
            match operand:
                case cst.Attribute(value=result, attr=cst.Name(value="returncode")):
                    assert not _is_cli_result(result, wrapper), (
                        "Include captured stderr and stdout in the exit-code assertion message."
                    )


def _immediate_statements(suite: cst.BaseSuite) -> Iterator[cst.BaseSmallStatement]:
    """
    Yield the immediate small statements in the function body.
    """
    if isinstance(suite, cst.SimpleStatementSuite):
        yield from suite.body
    elif isinstance(suite, cst.IndentedBlock):
        for statement in suite.body:
            if isinstance(statement, cst.SimpleStatementLine):
                yield from statement.body


def _is_cli_result(expression: cst.BaseExpression, wrapper: MetadataWrapper) -> bool:
    """
    Identify values assigned from the CLI test runner.
    """
    if _is_run_call(expression, wrapper):
        return True
    if not isinstance(expression, cst.Name):
        return False

    bindings = _bindings(expression, wrapper)
    if not bindings or _has_untracked_binding(expression, wrapper):
        return False
    parents = wrapper.resolve(ParentNodeProvider)
    for binding in bindings:
        if not isinstance(binding, Assignment):
            return False
        target = binding.node
        if not isinstance(target, cst.Name):
            return False
        assignment = parents[target]
        if isinstance(assignment, cst.AssignTarget):
            assignment = parents[assignment]
        if not isinstance(assignment, (cst.Assign, cst.AnnAssign)):
            return False
        if not _is_run_call(assignment.value, wrapper):
            return False
    return True


def _bindings(name: cst.Name, wrapper: MetadataWrapper) -> Collection[BaseAssignment]:
    """
    Look up the assignments referenced by a name.
    """
    scope = wrapper.resolve(ScopeProvider).get(name)
    if scope is None:
        return ()
    for access in scope.accesses[name]:
        if access.node is name:
            return access.referents
    return ()


def _is_run_call(node: cst.BaseExpression | None, wrapper: MetadataWrapper) -> bool:
    """
    Recognize an unshadowed call to the CLI test runner.
    """
    return (
        isinstance(node, cst.Call)
        and isinstance(node.func, cst.Name)
        and node.func.value in {"run_engtest", "invoke_cli"}
        and not _bindings(node.func, wrapper)
        and not _has_untracked_binding(node.func, wrapper)
    )


def _has_untracked_binding(name: cst.Name, wrapper: MetadataWrapper) -> bool:
    # ScopeProvider may miss bindings from match patterns and assignment expressions.
    """
    Check for bindings that scope metadata can miss.
    """
    target = matchers.Name(value=name.value)
    binding = (
        matchers.MatchAs(name=target)
        | matchers.MatchStar(name=target)
        | matchers.MatchMapping(rest=target)
        | matchers.NamedExpr(target=target)
    )
    return bool(matchers.findall(wrapper.module, binding))
