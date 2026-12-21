"""
Check the effective lint settings for a project.
"""

from pathlib import Path

from engtest import data, expect_error, param
from tests.lint_support import lint_tools, tally_source

TEST_RULES = {
    "test_file_sections",
    "test_body_length",
    "no_if_in_tests",
    "no_try_or_else_in_tests",
    "no_loops_in_tests",
    "no_compound_assertions",
    "no_conditional_assertions",
}

# --- Helpers ---


def lint_config(options: str) -> Path:
    """
    Create a project configuration with the given lint options.
    """
    config = data.tempdir() / "pyproject.toml"
    config.write_text(f"[tool.engtest.lint]\n{options}\n", encoding="utf-8")
    return config


# --- Tests ---


@param("", set())
@param('ignore = ["test_body_length"]', {"test_body_length"})
@param('ignore = ["test_file_sections"]', {"test_file_sections"})
@param('ignore = ["no_if_in_tests"]', {"no_if_in_tests"})
@param('ignore = ["no_try_or_else_in_tests"]', {"no_try_or_else_in_tests"})
@param('ignore = ["no_loops_in_tests"]', {"no_loops_in_tests"})
@param('ignore = ["no_compound_assertions"]', {"no_compound_assertions"})
@param('ignore = ["no_conditional_assertions"]', {"no_conditional_assertions"})
@param("defaults = false", TEST_RULES)
def test_independent_test_rules(options: str, disabled: set[str]) -> None:
    """
    Enable all test rules by default and allow each to be disabled independently.
    """
    config = lint_config(options)
    lint = lint_tools()

    enabled = {rule.__name__ for rule in lint.load_settings(config).rules([])}

    assert TEST_RULES - enabled == disabled


@param("", ["function_docstring", "multiline_docstring"])
@param('ignore = ["multiline_docstring"]', ["function_docstring"])
@param('ignore = ["function_docstring"]', ["multiline_docstring"])
@param("defaults = false", [])
def test_independent_docstring_rules(options: str, expected: list[str]) -> None:
    """
    Enable both docstring rules by default and allow either to run alone.
    """
    config = lint_config(options)
    source = 'def missing(): pass\ndef inline(): "Inline."'
    lint = lint_tools()

    rules = lint.load_settings(config).rules([])

    assert [item.rule_name for rule in rules for item in lint.check(rule, source)] == expected


@param("", ["function_length", "test_body_length"])
@param('ignore = ["test_body_length"]', ["function_length"])
@param('ignore = ["function_length"]', ["test_body_length"])
@param("defaults = false", [])
def test_independent_length_limits(options: str, expected: list[str]) -> None:
    """
    Apply the configured whole-function and test body limits independently.
    """
    config = lint_config(f"{options}\nfunction_length.max_lines = 5\ntest_body_length.max_lines = 1")
    source = 'def test_example():\n    """\n    Example.\n    """\n    assert first\n    assert second'
    lint = lint_tools()

    rules = lint.load_settings(config).rules([])

    assert [item.rule_name for rule in rules for item in lint.check(rule, source, path="test_example.py")] == expected


@param("accounts.py", 15, [])
@param("test_accounts.py", 9, ["Cognitive complexity is 10, limit is 9"])
def test_configured_complexity(path: str, maximum: int, expected: list[str]) -> None:
    """
    Replace either file default with the project's explicit limit.
    """
    config = lint_config(f"function_complexity.max_complexity = {maximum}")
    source = tally_source(10)
    lint = lint_tools()

    rules = lint.load_settings(config).rules([])
    violations = [item for rule in rules for item in lint.check(rule, source, path=path)]

    assert [item.message for item in violations if item.rule_name == "function_complexity"] == expected


def test_configured_rules() -> None:
    """
    Apply both limits and ignore only the requested rule.
    """
    config = lint_config(
        'ignore = ["function_docstring"]\nfunction_length.max_lines = 4\nfunction_complexity.max_complexity = 1'
    )
    source = "def count(items):\n    for item in items:\n        if item:\n            print(item)\n    return 0\n"
    lint = lint_tools()

    rules = lint.load_settings(config).rules([lint.defaults.function_length])

    violations = [item for rule in rules for item in lint.check(rule, source)]
    assert [(item.rule_name, item.message) for item in violations] == [
        ("function_length", "Function has 5 lines, limit is 4"),
        ("function_complexity", "Cognitive complexity is 3, limit is 1"),
    ]


@param("", ["no_nested_conditional_expressions", "comprehension_complexity", "condition_complexity"])
@param('ignore = ["no_nested_conditional_expressions"]', ["comprehension_complexity", "condition_complexity"])
@param('ignore = ["comprehension_complexity"]', ["no_nested_conditional_expressions", "condition_complexity"])
@param('ignore = ["condition_complexity"]', ["no_nested_conditional_expressions", "comprehension_complexity"])
@param("defaults = false", [])
def test_independent_expression_rules(options: str, expected: list[str]) -> None:
    """
    Enable the conditional and comprehension rules by default and skip Test Files entirely.
    """
    config = lint_config(options)
    source = "if a and b and c and d: x = [a if b else c if d else e for a in xs for b in a for c in b]"
    lint = lint_tools()

    rules = lint.load_settings(config).rules([])

    assert [item.rule_name for rule in rules for item in lint.check(rule, source)] == expected
    assert [item for rule in rules for item in lint.check(rule, source, path="nested/test_example.py")] == []


@param("comprehension_complexity.max_for_clauses = 1", ["comprehension_complexity"])
@param("condition_complexity.max_operands = 2", ["condition_complexity"])
def test_expression_limits(options: str, expected: list[str]) -> None:
    """
    Lower one limit without affecting the other.
    """
    config = lint_config(options)
    source = "if a and b and c: x = [b for a in xs for b in a]"
    lint = lint_tools()

    rules = lint.load_settings(config).rules([])

    assert [item.rule_name for rule in rules for item in lint.check(rule, source)] == expected


@param("", [2, 3])
@param('ignore = ["positional_argument_count"]', [])
@param("defaults = false", [])
@param('positional_argument_count.exempt = ["emit", "lib.send"]', [3])
@param("positional_argument_count.max_args = 2", [1, 2, 3])
@param('positional_argument_count = {max_args = 2, exempt = ["emit", "lib.send"]}', [3])
def test_call_options(options: str, expected: list[int]) -> None:
    """
    Match configured exemptions exactly and adjust the limit independently.
    """
    config = lint_config(options)
    source = "emit(a,b,c)\nlib.send(a,b,c,d,e,f)\nother.send(a,b,c,d,e,f)"
    lint = lint_tools()

    rules = lint.load_settings(config).rules([])

    assert [item.line for rule in rules for item in lint.check(rule, source)] == expected


# --- Failures ---


@param("positional_argument_count.max_args = true", "positional_argument_count.max_args")
@param("positional_argument_count.max_args = 0", "positional_argument_count.max_args")
@param("positional_argument_count.other = 1", "positional_argument_count.other")
@param("positional_argument_count = 1", "positional_argument_count", TypeError)
@param('positional_argument_count.exempt = "foo"', "positional_argument_count.exempt", TypeError)
@param('positional_argument_count.exempt = ["lib..send"]', "positional_argument_count.exempt")
@param("defaults = 1", "defaults", TypeError)
@param('ignore = "function_length"', "ignore", TypeError)
@param('ignore = ["typo"]', "typo")
@param("function_length = false", "function_length", TypeError)
@param("function_length.limit = 20", "function_length.limit")
@param("function_length.max_lines = true", "function_length.max_lines")
@param("function_length.max_lines = 0", "function_length.max_lines")
@param("test_body_length = false", "test_body_length", TypeError)
@param("test_body_length.limit = 20", "test_body_length.limit")
@param("test_body_length.max_lines = true", "test_body_length.max_lines")
@param("test_body_length.max_lines = 0", "test_body_length.max_lines")
@param("test_body_length.max_lines = -1", "test_body_length.max_lines")
@param("defaults = false\ntest_body_length.max_lines = 1.5", "test_body_length.max_lines")
@param("function_complexity.max_complexity = -1", "function_complexity.max_complexity")
@param("defaults = false\nfunction_complexity.max_complexity = 1.5", "function_complexity.max_complexity")
@param("comprehension_complexity.max_for_clauses = true", "comprehension_complexity.max_for_clauses")
@param("comprehension_complexity.max_for_clauses = 0", "comprehension_complexity.max_for_clauses")
@param("condition_complexity.max_operands = 1.5", "condition_complexity.max_operands")
@param("condition_complexity.max_operands = -1", "condition_complexity.max_operands")
def test_invalid_lint_options(options: str, name: str, error_type: type[Exception] = ValueError) -> None:
    """
    Identify unknown settings and invalid values even with defaults off.
    """
    config = lint_config(options)
    lint = lint_tools()

    error = expect_error(error_type, lint.load_settings, config)

    assert name in str(error)
