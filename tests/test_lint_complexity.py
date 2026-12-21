"""
Exercise Engtest's cognitive complexity rule at the public source-check seam.
"""

from pathlib import Path
from textwrap import indent

from engtest import param
from tests.lint_support import lint_tools, tally_source

TALLY = Path(__file__).parent / "data" / "lint_complexity" / "tally.py.txt"


# --- Tests ---


def test_complexity_accepts_straight_line_and_leading_guards() -> None:
    """
    Keep a straight-line function and many simple leading guards within the limit.
    """
    guards = "".join(f"    if number == {n}:\n        return 0\n" for n in range(23))
    source = (
        "def dampen(number):\n"
        + guards
        + "    excess = number - 23\n"
        + "    return excess / 2\n"
        + "def double(value):\n    return value * 2\n"
    )
    lint = lint_tools()

    violations = lint.check(lint.defaults.function_complexity, source)

    assert violations == []


@param("test_accounts.py", 15)
@param("accounts.py", 9)
def test_complexity_accepts_the_limit(path: str, score: int) -> None:
    """
    Allow scores up to the limit for each file type.
    """
    source = tally_source(score)
    lint = lint_tools()

    violations = lint.check(lint.defaults.function_complexity, source, path=path)

    assert violations == []


@param("class K:\n    pass\n    \fdef outer():\n    return 1\n")
@param("def outer():\n\f    def inner():\n\f        return 1\n")
def test_complexity_respects_form_feed_indentation(source: str) -> None:
    """
    Handle definitions whose effective indentation resets at a form feed.
    """
    lint = lint_tools()

    violations = lint.check(lint.defaults.function_complexity, source)

    assert violations == []


# --- Failures ---


def test_complexity_reports_production_over_limit() -> None:
    """
    Report a score of ten even for a test-like name outside a Test File.
    """
    source = tally_source(10, name="test_tally")
    lint = lint_tools()

    violations = lint.check(lint.defaults.function_complexity, source, path="tests/helpers.py")

    assert [item.message for item in violations] == ["Cognitive complexity is 10, limit is 9"]


def test_complexity_reports_nested_work_at_its_own_definition() -> None:
    """
    Attribute the additional branch to the nested function alone.
    """
    tally = TALLY.read_text(encoding="utf-8").replace(
        "    return total", "    if total < 0:\n        total = 0\n    return total"
    )
    nested = "@register\n" + tally.replace("def tally", "async def tally")
    source = "def build_tally():\n" + indent(nested, "    ") + "    return tally\n"
    lint = lint_tools()

    violations = lint.check(lint.defaults.function_complexity, source, path="tests/test_branches.py")

    assert [(item.function, item.line, item.column, item.message) for item in violations] == [
        ("tally", 3, 5, "Cognitive complexity is 16, limit is 15")
    ]


@param("if total and accounts and include_closed: total += 1", 17)
@param("if total and accounts or include_closed: total += 1", 18)
@param("if total or accounts and include_closed or discount: total += 1", 19)
@param("if total: total -= 1\nif discount: total -= 1", 17)
@param("if total:\n    if discount: total -= 1", 18)
@param("for price in prices:\n    if not price:\n        continue", 19)
@param("try: total += 1\nexcept* ValueError: total = 0", 16)
@param(
    "try: total += 1\nexcept ValueError: total = 0\nelse:\n    if total: total += 1",
    19,
)
@param("match total:\n    case 0 if include_closed: total += 1", 17)
@param("total += sum(item.price for row in rows for item in row if item.open)", 19)
def test_complexity_counts_additional_flow(statement: str, score: int) -> None:
    """
    Charge for additional control flow inside statements and expressions.
    """
    tally = TALLY.read_text(encoding="utf-8")
    source = tally.replace("    return total", indent(statement, "    ") + "\n    return total")
    lint = lint_tools()

    violations = lint.check(lint.defaults.function_complexity, source)

    assert [item.message for item in violations] == [f"Cognitive complexity is {score}, limit is 9"]
