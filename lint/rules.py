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

from engtest.lint import Function, rule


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
        for result in _unchecked_exit_codes(statement):
            assert not _is_cli_result(result, wrapper), (
                "Include captured stderr and stdout in the exit-code assertion message."
            )


def _unchecked_exit_codes(statement: cst.BaseSmallStatement) -> Iterator[cst.BaseExpression]:
    """
    Yield results whose return codes are compared without a diagnostic message.
    """
    if not isinstance(statement, cst.Assert) or statement.msg is not None:
        return
    comparison = statement.test
    if not isinstance(comparison, cst.Comparison):
        return
    operands = (comparison.left, *(item.comparator for item in comparison.comparisons))
    for operand in operands:
        if isinstance(operand, cst.Attribute) and operand.attr.value == "returncode":
            yield operand.value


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
    return all(_assigned_from_runner(binding, wrapper) for binding in bindings)


def _assigned_from_runner(binding: BaseAssignment, wrapper: MetadataWrapper) -> bool:
    """
    Check the value assigned to one name by a plain or annotated assignment.
    """
    if not isinstance(binding, Assignment) or not isinstance(binding.node, cst.Name):
        return False
    parents = wrapper.resolve(ParentNodeProvider)
    assignment = parents[binding.node]
    if isinstance(assignment, cst.AssignTarget):
        assignment = parents[assignment]
    if not isinstance(assignment, (cst.Assign, cst.AnnAssign)):
        return False
    return _is_run_call(assignment.value, wrapper)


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
