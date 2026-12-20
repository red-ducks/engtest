from pathlib import Path

from engtest import param

DEFINITIONS = Path(__file__).parent / "data" / "lint_test_control_flow" / "definitions.py.txt"


# --- Tests ---


@param("tests/helpers.py")
def test_ignores_files_outside_the_test_scope(path: str) -> None:
    """
    Leave production files and non-test suite modules outside the rule.
    """
    source = DEFINITIONS.read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import no_try_or_else_in_tests

    violations = check(no_try_or_else_in_tests, source, path=path)

    assert violations == []


# --- Failures ---


@param("src/test_examples.py")
@param("test_examples.py")
@param("tests/test_examples.py")
@param("integration/cli/test_examples.py")
@param("integration/api/test_examples.py")
def test_reports_forbidden_control_flow(path: str) -> None:
    """
    Report disallowed statements with guidance for the test author.
    """
    source = DEFINITIONS.read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import no_try_or_else_in_tests

    violations = check(no_try_or_else_in_tests, source, path=path)

    assert [(item.function, item.message) for item in violations] == [
        ("test_try", "Use expect_error for expected exceptions or move try into a helper"),
        ("test_finally", "Use expect_error for expected exceptions or move try into a helper"),
        ("test_except_star", "Use expect_error for expected exceptions or move try into a helper"),
        ("test_nested_else", "Replace the else clause with a separate test case or an early exit"),
        ("test_loop_else", "Replace the else clause with a separate test case or an early exit"),
    ]


@param("src/test_examples.py", ["test_nested_else", "test_if_and_elif"])
@param("test_examples.py", ["test_nested_else", "test_if_and_elif"])
@param("tests/helpers.py", [])
def test_reports_if_statements_only_in_test_bodies(path: str, expected: list[str]) -> None:
    """
    Catch nested and direct branches while allowing expressions, filters and helpers.
    """
    source = DEFINITIONS.read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import no_if_in_tests

    violations = check(no_if_in_tests, source, path=path)

    assert [(item.function, item.message) for item in violations] == [
        (name, "Split the cases into separate tests or move conditional setup into a helper") for name in expected
    ]


@param(
    "tests/test_examples.py",
    ["test_nested_else", "test_loop_else", "test_nested_while", "test_async_for", "test_optional_link"],
)
@param("tests/helpers.py", [])
def test_reports_loops_only_in_test_bodies(path: str, expected: list[str]) -> None:
    """
    Reject loop statements while allowing comprehensions, generators and helper loops.
    """
    source = DEFINITIONS.read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import no_loops_in_tests

    violations = check(no_loops_in_tests, source, path=path)

    assert [(item.function, item.message) for item in violations] == [
        (name, "Use parameter rows, compare collections or move repeated setup into a helper") for name in expected
    ]
