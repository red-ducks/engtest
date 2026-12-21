"""
Default rules for engtest lint.
"""

import fnmatch
import io
import tokenize
from collections.abc import Iterator
from pathlib import Path

import libcst as cst
from libcst.metadata import ClassScope, MetadataWrapper, Scope, ScopeProvider

from engtest.discovery import TEST_FILE_PATTERN
from engtest.lint import Function, IfHeader, Rule, _ExpressionRule, rule
from engtest.lint._complexity import complexity
from engtest.lint._sections import check_sections
from engtest.lint._source import _Docstring, _Expression, _Module, is_indented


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


def _complexity_rule(limit: int | None = None) -> Rule:
    """
    Bind the project's complexity limit to its rule.
    """

    @rule
    def function_complexity(function: Function) -> None:
        """
        Limit the control-flow complexity of each function.
        """
        maximum = limit
        if maximum is None:
            maximum = 15 if _is_test_file(function.path) else 9
        score = complexity(function.source)
        assert score <= maximum, f"Cognitive complexity is {score}, limit is {maximum}"

    return function_complexity


function_length = _length_rule(50)
test_body_length = _test_body_length_rule(30)
function_complexity = _complexity_rule()


@rule
def no_nested_conditional_expressions(expression: _Expression) -> None:
    """
    Keep conditional expressions out of other conditional expressions.
    """
    if not isinstance(expression.node, cst.IfExp) or _is_test_file(expression.path):
        return
    assert not expression.conditional_depth, "Move the nested conditional into a separate statement"


def _comprehension_rule(limit: int) -> _ExpressionRule:
    """
    Bind the maximum number of clauses per comprehension.
    """

    @rule
    def comprehension_complexity(expression: _Expression) -> None:
        """
        Follow only this comprehension's chain of for clauses.
        """
        node = expression.node
        if not isinstance(node, cst.BaseComp) or _is_test_file(expression.path):
            return
        count = 0
        clause: cst.CompFor | None = node.for_in
        while clause is not None:
            count += 1
            clause = clause.inner_for_in
        assert count <= limit, f"Comprehension has {count} for clauses, limit is {limit}"

    return comprehension_complexity


def _operand_count(node: cst.BaseExpression) -> int:
    """
    Count leaves of a boolean expression, treating negation as transparent.
    """
    if isinstance(node, cst.BooleanOperation):
        return _operand_count(node.left) + _operand_count(node.right)
    if isinstance(node, cst.UnaryOperation) and isinstance(node.operator, cst.Not):
        return _operand_count(node.expression)
    return 1


def _condition_rule(limit: int) -> _ExpressionRule:
    """
    Bind the maximum number of operands in a statement condition.
    """

    @rule
    def condition_complexity(expression: _Expression) -> None:
        """
        Limit boolean operands in if, elif and while conditions.
        """
        node = expression.node
        if not isinstance(node, (cst.If, cst.While)) or _is_test_file(expression.path):
            return
        count = _operand_count(node.test)
        assert count <= limit, f"Condition has {count} operands, limit is {limit}"

    return condition_complexity


comprehension_complexity = _comprehension_rule(2)
condition_complexity = _condition_rule(3)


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


def _call_rule(limit: int = 5, exempt: frozenset[str] = frozenset()) -> _ExpressionRule:
    """
    Bind the positional limit and configured call names.
    """

    @rule
    def positional_argument_count(expression: _Expression) -> None:
        """
        Limit explicit positional arguments at each call site.
        """
        node = expression.node
        if not isinstance(node, cst.Call) or _is_test_file(expression.path):
            return
        count = sum(arg.keyword is None and not arg.star for arg in node.args)
        if count <= limit or _call_name(node.func) in exempt:
            return
        assert _allows_long_call(node, expression.wrapper), f"Call has {count} positional arguments, limit is {limit}"

    return positional_argument_count


positional_argument_count = _call_rule()


def _call_name(func: cst.BaseExpression) -> str:
    """
    Match only simple and dotted names as written at the call site.
    """
    parts = []
    while isinstance(func, cst.Attribute):
        parts.append(func.attr.value)
        func = func.value
    if not isinstance(func, cst.Name):
        return ""
    return ".".join([func.value, *reversed(parts)])


def _allows_long_call(call: cst.Call, wrapper: MetadataWrapper) -> bool:
    """
    Look up local signatures only when the call exceeds the limit.
    """
    scope = wrapper.resolve(ScopeProvider).get(call)
    if scope is None:
        return False
    definition = _local_definition(call.func, scope, wrapper)
    if not isinstance(definition, (cst.FunctionDef, cst.Lambda)):
        return False
    params = definition.params
    return bool(params.posonly_params) or isinstance(params.star_arg, cst.Param)


def _local_definition(func: cst.BaseExpression, scope: Scope, wrapper: MetadataWrapper) -> cst.CSTNode | None:
    """
    Resolve direct names and methods on a local class or its receiver.
    """
    if isinstance(func, cst.Lambda):
        return func
    target = _call_target(func, scope)
    if isinstance(target, cst.ClassDef):
        return _class_method(target, func, wrapper)
    if isinstance(func, cst.Name):
        return target
    return None


def _call_target(func: cst.BaseExpression, scope: Scope) -> cst.CSTNode | None:
    """
    Find a unique local binding, resolving self and cls receivers to their class.
    """
    owner = func.value if isinstance(func, cst.Attribute) else func
    if not isinstance(owner, cst.Name):
        return None
    bindings = scope[owner.value]
    if len(bindings) != 1:
        return None
    binding = next(iter(bindings))
    target = getattr(binding, "node", None)
    if not isinstance(func, cst.Attribute) or owner.value not in {"self", "cls"}:
        return target
    if isinstance(target, cst.Param) and isinstance(binding.scope.parent, ClassScope):
        return binding.scope.parent.node
    return target


def _class_method(target: cst.ClassDef, func: cst.BaseExpression, wrapper: MetadataWrapper) -> cst.CSTNode | None:
    """
    Use only unambiguous class bindings, preferring __init__ for constructors.
    """
    scope = wrapper.resolve(ScopeProvider).get(target.body.body[0])
    if not isinstance(scope, ClassScope):
        return None
    method = func.attr.value if isinstance(func, cst.Attribute) else "__init__"
    bindings = scope.assignments[method]
    if isinstance(func, cst.Name) and not bindings:
        bindings = scope.assignments["__new__"]
    if len(bindings) != 1:
        return None
    return getattr(next(iter(bindings)), "node", None)
