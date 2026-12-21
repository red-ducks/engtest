from pathlib import Path

from engtest import param

DEFINITIONS = Path(__file__).parent / "data" / "lint_assertions.py.txt"

# --- Failures ---


@param("src/test_examples.py", ["test_conjunction", "test_parenthesized"])
@param("tests/helpers.py", [])
def test_reports_only_outer_conjunctions(path: str, expected: list[str]) -> None:
    """
    Split top-level conjunctions while allowing alternatives and nested operations.
    """
    source = DEFINITIONS.read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import no_compound_assertions

    violations = check(no_compound_assertions, source, path=path)

    assert [(item.function, item.message) for item in violations] == [
        (name, "Split the conditions joined by and into separate assertions") for name in expected
    ]


@param("test_examples.py", ["test_conditional", "test_comparison"])
@param("tests/helpers.py", [])
def test_reports_conditionals_only_inside_asserted_conditions(path: str, expected: list[str]) -> None:
    """
    Find conditional expressions at any depth while allowing setup, messages and filters.
    """
    source = DEFINITIONS.read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import no_conditional_assertions

    violations = check(no_conditional_assertions, source, path=path)

    assert [(item.function, item.message) for item in violations] == [
        (name, "Use explicit expected values or separate test cases") for name in expected
    ]
