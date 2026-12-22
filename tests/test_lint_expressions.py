"""
Check production expressions through the public lint interface.
"""

from engtest import param
from tests.lint_support import lint_tools

# --- Tests ---


def test_separate_conditionals() -> None:
    """
    Allow independent choices in one expression.
    """
    lint = lint_tools()

    assert lint.check(lint.defaults.no_nested_conditional_expressions, "pair = (a if b else c, d if e else f)") == []


def test_separate_comprehensions() -> None:
    """
    Allow two loops per comprehension, even inside another comprehension.
    """
    lint = lint_tools()

    assert lint.check(lint.defaults.comprehension_complexity, "[[x for a in b for x in a] for c in d for b in c]") == []


@param("if a and not (b or c): pass")
@param("while check(a or b) or (a and b) == c or x < y < z: pass")
@param("v = a if a and b and c and d else b")
@param("v = [a for a in xs if a and b and c and d]")
def test_simple_conditions(source: str) -> None:
    """
    Count calls and comparisons once and ignore conditions outside statement headers.
    """
    lint = lint_tools()

    assert lint.check(lint.defaults.condition_complexity, source) == []


# --- Failures ---


@param("x = a if b else c if d else e", 17)
@param("x = (a if b else c) if d else e", 6)
@param("x = a if call(b if c else d) else e", 15)
def test_nested_conditionals(source: str, column: int) -> None:
    """
    Point to the nested choice in either branch or the condition.
    """
    lint = lint_tools()

    violations = lint.check(lint.defaults.no_nested_conditional_expressions, source)

    assert [(item.line, item.column) for item in violations] == [(1, column)]


@param("[x for a in seq for b in a for x in b]")
@param("{x for a in seq for b in a for x in b}")
@param("{x: b for a in seq for b in a for x in b}")
@param("(x async for a in seq for b in a async for x in b)")
def test_long_comprehension(expression: str) -> None:
    """
    Count all for clauses in one comprehension, including async clauses.
    """
    source = f"async def collect():\n    return {expression}"
    lint = lint_tools()

    violations = lint.check(lint.defaults.comprehension_complexity, source)

    assert [(item.line, item.message) for item in violations] == [(2, "Comprehension has 3 for clauses, limit is 2")]


@param("if a and b and c and d: pass", 1)
@param("if a: pass\nelif not (a or b and c) and d: pass", 2)
@param("def f():\n    while (a and b) or not (c or d): pass", 2)
def test_long_conditions(source: str, line: int) -> None:
    """
    Count operands through mixed boolean operations, negation and grouping.
    """
    lint = lint_tools()

    violations = lint.check(lint.defaults.condition_complexity, source)

    assert [(item.line, item.message) for item in violations] == [(line, "Condition has 4 operands, limit is 3")]
