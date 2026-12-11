"""
Score control flow for Engtest's project lint checks.
"""

from collections.abc import Iterator

import libcst

from engtest.lint import Function, rule

_LIMIT = 22


@rule
def function_complexity(function: Function) -> None:
    """
    Limit the control-flow complexity of each function.
    """
    score = _body_score(_definition(function.source))
    assert score <= _LIMIT, f"Cognitive complexity is {score}, limit is {_LIMIT}"


def _definition(source: str) -> libcst.FunctionDef:
    """
    Parse the function source, preserving the indentation of nested definitions.
    """
    indent = source[: len(source) - len(source.lstrip(" \t\f"))]
    # A form feed resets the indentation before the declaration.
    if indent.rpartition("\f")[2]:
        wrapper = libcst.parse_module("if True:\n" + source).body[0]
        assert isinstance(wrapper, libcst.If)
        assert isinstance(wrapper.body, libcst.IndentedBlock)
        definition = wrapper.body.body[0]
    else:
        definition = libcst.parse_module(source).body[0]
    assert isinstance(definition, libcst.FunctionDef)
    return definition


def _body_score(definition: libcst.FunctionDef) -> int:
    """
    Score the function's own statements and discount its leading exit guards.
    """
    statements = _statements(definition.body)
    if definition.get_docstring(clean=False) is not None:
        next(statements)
    score = 0
    leading = True
    for statement in statements:
        if leading and isinstance(statement, libcst.If) and _is_guard(statement):
            score += _score(statement.test, 0) + _score(statement.body, 0)
            continue
        leading = False
        score += _score(statement, 0)
    return score


def _statements(
    suite: libcst.BaseSuite,
) -> Iterator[libcst.BaseStatement | libcst.BaseSmallStatement]:
    """
    Yield immediate statements individually, including semicolon-separated statements.
    """
    if isinstance(suite, libcst.SimpleStatementSuite):
        yield from suite.body
        return
    assert isinstance(suite, libcst.IndentedBlock)
    for statement in suite.body:
        if isinstance(statement, libcst.SimpleStatementLine):
            yield from statement.body
        else:
            yield statement


def _is_guard(statement: libcst.If) -> bool:
    """
    Recognize a standalone if whose only action is to return or raise.
    """
    statements = tuple(_statements(statement.body))
    return (
        statement.orelse is None
        and len(statements) == 1
        and isinstance(statements[0], (libcst.Return, libcst.Raise))
    )


def _score(node: libcst.CSTNode | None, depth: int) -> int:
    """
    Count decisions and flow breaks, increasing the cost inside control flow.
    """
    match node:
        case None | libcst.FunctionDef() | libcst.ClassDef() | libcst.Lambda():
            return 0
        case libcst.If():
            return _if_score(node, depth)
        case libcst.For():
            return _loop_score(node, node.iter, depth)
        case libcst.While():
            return _loop_score(node, node.test, depth)
        case libcst.Else():
            return 1 + _score(node.body, depth + 1)
        case libcst.ExceptHandler() | libcst.ExceptStarHandler():
            return 1 + depth + _score(node.type, depth) + _score(node.body, depth + 1)
        case libcst.Match():
            return (
                1
                + depth
                + _score(node.subject, depth)
                + sum(_score(case, depth) for case in node.cases)
            )
        case libcst.MatchCase():
            guard = 1 + depth + _score(node.guard, depth) if node.guard else 0
            return guard + _score(node.body, depth + 1)
        case libcst.IfExp():
            return (
                1
                + depth
                + _score(node.test, depth)
                + _score(node.body, depth + 1)
                + _score(node.orelse, depth + 1)
            )
        case libcst.BooleanOperation():
            return _boolean_runs(node, depth)
        case libcst.ListComp() | libcst.SetComp() | libcst.GeneratorExp():
            return _comprehension(node.for_in, depth, node.elt)
        case libcst.DictComp():
            return _comprehension(node.for_in, depth, node.key, node.value)
        case libcst.Break() | libcst.Continue():
            return 1
        case _:
            return sum(_score(child, depth) for child in node.children)


def _if_score(node: libcst.If, depth: int, *, elif_branch: bool = False) -> int:
    """
    Treat an elif as a sibling branch and an indented if as a nested decision.
    """
    decision = 1 if elif_branch else 1 + depth
    total = decision + _score(node.test, depth) + _score(node.body, depth + 1)
    if isinstance(node.orelse, libcst.If):
        return total + _if_score(node.orelse, depth, elif_branch=True)
    return total + _score(node.orelse, depth)


def _loop_score(
    node: libcst.For | libcst.While, header: libcst.BaseExpression, depth: int
) -> int:
    """
    Count the loop and score its body at one additional level of nesting.
    """
    return (
        1
        + depth
        + _score(header, depth)
        + _score(node.body, depth + 1)
        + _score(node.orelse, depth)
    )


def _boolean_runs(node: libcst.BooleanOperation, depth: int) -> int:
    """
    Charge once for a chain of the same boolean operator and again when it changes.
    """
    score = 0
    previous = None
    for term in _boolean_terms(node):
        if isinstance(term, libcst.BaseBooleanOp):
            operator = type(term)
            score += int(operator is not previous)
            previous = operator
        else:
            score += _score(term, depth)
    return score


def _boolean_terms(
    node: libcst.BaseExpression,
) -> Iterator[libcst.BaseExpression | libcst.BaseBooleanOp]:
    """
    Visit the operands and operators in source order across precedence groups.
    """
    if isinstance(node, libcst.BooleanOperation):
        yield from _boolean_terms(node.left)
        yield node.operator
        yield from _boolean_terms(node.right)
    else:
        yield node


def _comprehension(
    clause: libcst.CompFor, depth: int, *values: libcst.BaseExpression
) -> int:
    """
    Keep a single simple iteration free, and count added generators and filters.
    """
    score = _comprehension_clause(clause, depth)
    while clause.inner_for_in is not None:
        clause = clause.inner_for_in
        depth += 1
        score += 1 + depth + _comprehension_clause(clause, depth)
    return score + sum(_score(value, depth + 1) for value in values)


def _comprehension_clause(clause: libcst.CompFor, depth: int) -> int:
    """
    Score a generator's iterable and each filter at its current nesting depth.
    """
    return _score(clause.iter, depth) + sum(
        1 + depth + _score(condition.test, depth) for condition in clause.ifs
    )
