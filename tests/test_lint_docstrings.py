"""
Exercise the default docstring rules through Engtest's public check API.
"""

from pathlib import Path

from engtest import param

MISSING_DOCSTRING = "Function must have a nonblank docstring"
FIXTURES = Path(__file__).parent / "data" / "lint_docstrings"


# --- Tests ---


@param('"""\nOne line.\n"""')
@param('R"""\r\nRaw \\n text.\r\n"""')
@param('U"""\n\n"""')
@param('b"bytes"')
@param('f"formatted"')
@param('"not" + " a docstring"')
@param('value = "assignment"\n"later string"')
@param('class Reader:\n    """\n    Read files.\n    """')
@param('async def read():\n    r"""\n    Read files.\n    """')
@param("def missing(): pass")
def test_allowed_docstring_layouts_and_other_strings(source: str) -> None:
    """
    Allow prefixed and blank layouts and skip statements without a docstring.
    """
    from engtest.lint import check
    from engtest.lint.defaults import multiline_docstring

    violations = check(multiline_docstring, source)

    assert violations == []


# --- Failures ---


def test_docstrings_cover_every_definition() -> None:
    """
    Require docs on private, async, nested, test, and stub definitions.
    """
    source = (FIXTURES / "definitions.py.txt").read_text(encoding="utf-8")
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


@param('""', [MISSING_DOCSTRING])
@param('"  \\t "', [MISSING_DOCSTRING])
@param('b"Read the file."', [MISSING_DOCSTRING])
@param('f"Read the file."', [MISSING_DOCSTRING])
@param('"Read" + " the file."', [MISSING_DOCSTRING])
@param('pass; "Read the file."', [MISSING_DOCSTRING])
@param('("Read" " the file.")', [])
@param('"Read the file."; pass', [])
def test_docstrings_must_be_leading_nonblank_strings(first_line: str, expected: list[str]) -> None:
    """
    Apply Python's docstring rules and reject empty or whitespace-only text.
    """
    source = f"def sample():\n    # Read a fixture.\n    {first_line}\n"
    from engtest.lint import check
    from engtest.lint.defaults import function_docstring

    violations = check(function_docstring, source)

    assert [item.message for item in violations] == expected


@param('"""Inline."""')
@param("'''\nText.\n'''")
@param('"""\\nText.\\n"""')
@param('"Joined" " strings."')
@param('"""\nText.\n"""  # comment')
def test_malformed_module_docstring(literal: str) -> None:
    """
    Report a malformed module docstring at the opening quote.
    """
    from engtest.lint import check
    from engtest.lint.defaults import multiline_docstring

    violations = check(multiline_docstring, f"# Header\n{literal}\n")

    assert [(item.line, item.column) for item in violations] == [(2, 1)]


def test_docstring_positions_across_scopes() -> None:
    """
    Locate every malformed docstring, including nested and async definitions.
    """
    source = (FIXTURES / "layout.py.txt").read_text(encoding="utf-8")
    from engtest.lint import check
    from engtest.lint.defaults import multiline_docstring

    violations = check(multiline_docstring, source, path="layout.py")

    assert [(item.line, item.column) for item in violations] == [(1, 1), (4, 5), (8, 9), (11, 23)]
    assert all(item.path == "layout.py" for item in violations)
