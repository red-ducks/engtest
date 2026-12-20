"""
Exercise the project docstring rule through Engtest's public check API.
"""

from pathlib import Path

from engtest import param

DEFINITIONS = Path(__file__).parent / "data" / "lint_docstrings" / "definitions.py.txt"


# --- Failures ---


def test_docstrings_cover_every_definition() -> None:
    """
    Require docs on private, async, nested, test, and stub definitions.
    """
    source = DEFINITIONS.read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import function_docstring

    violations = check(function_docstring, source, path="definitions.py")

    assert [(item.function, item.line, item.column) for item in violations] == [
        ("start", 5, 5),
        ("_execute", 13, 5),
        ("convert", 21, 1),
        ("_nested", 31, 5),
        ("test_result", 37, 1),
    ]
    assert all(item.path == "definitions.py" for item in violations)


@param('""', False)
@param('"  \\t "', False)
@param('b"Read the file."', False)
@param('f"Read the file."', False)
@param('"Read" + " the file."', False)
@param('pass; "Read the file."', False)
@param('("Read" " the file.")', True)
@param('"Read the file."; pass', True)
def test_docstrings_must_be_leading_nonblank_strings(first_line: str, valid: bool) -> None:
    """
    Apply Python's docstring rules and reject empty or whitespace-only text.
    """
    source = f"def sample():\n    # Read a fixture.\n    {first_line}\n"
    from engtest.lint import check
    from engtest.lint.defaults import function_docstring

    violations = check(function_docstring, source)

    assert [item.message for item in violations] == ([] if valid else ["Function must have a nonblank docstring"])
