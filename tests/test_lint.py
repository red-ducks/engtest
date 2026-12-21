"""
Exercise lint rules through the source-string API.
"""

from engtest import param

VALID = """\
def test_addition():
    number = 10
    increment = 5

    result = add(number, increment)

    assert result == 15
"""
WITHOUT_ARRANGE = """\
def test_act_assert(number):
    result = add(number, 5)

    assert result == 15
"""

WITH_MULTILINE_EXPRESSION = VALID.replace(
    "    number = 10",
    '    text = """first\n\nlast"""\n    number = (\n        10\n\n    )',
)
WITH_CONDITIONAL_ASSERTION = VALID.replace(
    "    assert result == 15",
    "    if result:\n        value = result\n\n        assert value == 15",
)
WITH_NESTED_ASSERTIONS = VALID.replace(
    "    assert result == 15",
    "    def inner():\n        assert result == 15\n    class Guard:\n        assert result == 15",
)
WITH_PHASE_COMMENTS = (
    VALID.replace(
        "    number = 10",
        '    """Add two numbers."""\n\n    # Arrange\n    number = 10',
    )
    .replace("    increment", "    # Increment\n    increment")
    .replace("    result", "    # Act\n    result")
    .replace("    assert", "    # Assert\n    assert")
)


# --- Tests ---


def test_function_and_block_source() -> None:
    """
    Expose the original formatting and immediate statement fragments.
    """
    source = (
        "@marker\r\n"
        "async def decorated():\r\n"
        '    """Keep me in the function source."""\r\n'
        "    first = 1; second = 2  # inline\r\n"
        "\r\n"
        "    # Verify the values.\r\n"
        "    assert first < second"
    )
    from engtest.lint import check
    from tests.lint_fixtures import inspect_source

    violations = check(inspect_source, source)

    assert violations == []


@param("example.py", "def test_outside():")
@param("test_example.py", "def helper():")
@param("test_example.py", "class Example:\n    def test_method(self):")
@param("test_example.py", "def helper():\n    def test_nested():")
def test_body_length_scope(path: str, header: str) -> None:
    """
    Exempt helpers, nested tests, methods and functions outside test files.
    """
    source = header + "\n" + "        pass\n" * 31
    from engtest.lint import check
    from engtest.lint.defaults import test_body_length

    violations = check(test_body_length, source, path=path)

    assert violations == []


def test_docstring_only_body() -> None:
    """
    A docstring alone leaves a zero-line body.
    """
    source = 'def test_empty():\n    """\n' + "    Example.\n" * 31 + '    """'
    from engtest.lint import check
    from tests.lint_fixtures import require_empty_body

    violations = check(require_empty_body, source, path="test_example.py")

    assert violations == []


# --- Failures ---


def test_rule_receives_functions() -> None:
    """
    Report a violation for each function whose line count fails the rule.
    """
    source = "def first():\n    pass\n\ndef second():\n    pass\n"
    from engtest.lint import check
    from tests.lint_fixtures import require_short_function

    violations = check(require_short_function, source)

    assert [violation.line for violation in violations] == [1, 4]
    assertion = violations[0].assertion
    assert assertion is not None
    assert assertion.expected == "1"
    assert assertion.actual == "2"


def test_function_length_limit() -> None:
    """
    Accept 50 physical lines and report a function with 51.
    """
    source = (
        "@decorator\ndef at_limit():\n"
        + "    pass\n" * 48
        + "\nasync def over_limit():\n"
        + "    # Keep this comment in the line count.\n\n"
        + "    pass\n" * 48
    )
    from engtest.lint import check
    from engtest.lint.defaults import function_length

    violations = check(function_length, source)

    assert [(item.function, item.message) for item in violations] == [
        ("over_limit", "Function has 51 lines, limit is 50")
    ]


def test_body_length_limit() -> None:
    """
    Count internal comments, blanks and multiline statements through the last parenthesis.
    """
    source = (
        '@param(1)\ndef test_at_limit(\n    value,\n):\n    """\n    Check value.\n    """\n'
        "    # Before the first statement.\n\n"
        + "    assert value\n" * 30
        + "\n    # After the last statement.\n"
        + "def test_over_limit():\n    (\n        setup()\n    )\n"
        + "    pass\n" * 23
        + "\n    # Verify.\n    assert (\n        result\n    )"
    )
    from engtest.lint import check
    from engtest.lint.defaults import test_body_length

    violations = check(test_body_length, source, path="nested/test_example.py")

    assert [(item.function, item.message) for item in violations] == [
        ("test_over_limit", "Test body has 31 lines, limit is 30")
    ]


@param(VALID, [])
@param("def test_direct(path):\n    assert path.read_text().strip() == path.stem\n", [])
@param(
    "def test_direct(value):\n    assert(value > 0)\n    assert value < 10\n",
    [],
)
@param(WITHOUT_ARRANGE, [])
@param(WITHOUT_ARRANGE.replace("\n\n", "\n\n\n"), ["assert blank_lines_before == 1"])
@param(
    WITHOUT_ARRANGE.replace("assert result == 15", "print(result)"),
    ["assert blocks[-1].contains_assertion"],
)
@param(
    VALID.replace("\n\n", "\n"),
    ["assert all(_is_assertion(statement) for statement in blocks[0].statements)"],
)
@param(
    VALID.replace("test_", "ｔｅｓｔ_").replace("\n\n", "\n"),
    ["assert all(_is_assertion(statement) for statement in blocks[0].statements)"],
)
@param(VALID.replace("\n\n", "\n\n\n", 1), ["assert blank_lines_before == 1"])
@param(VALID.replace(")\n\n", ")\n\n\n"), ["assert blank_lines_before == 1"])
@param(
    VALID.replace("assert result == 15", "print(result)"),
    ["assert blocks[-1].contains_assertion"],
)
@param(VALID.replace("    increment", "\n    increment"), ["assert block_count in (1, 2, 3)"])
@param(VALID.replace("test_addition", "helper").replace("\n\n", "\n"), [])
@param(WITH_MULTILINE_EXPRESSION, [])
@param(WITH_CONDITIONAL_ASSERTION, [])
@param(WITH_NESTED_ASSERTIONS, ["assert blocks[-1].contains_assertion"])
@param(WITH_PHASE_COMMENTS, [])
def test_arrange_act_assert_layout(source: str, expected: list[str]) -> None:
    """
    Distinguish phase separators from whitespace inside Python statements.
    """
    from engtest.lint import check
    from engtest.lint.defaults import arrange_act_assert

    violations = check(arrange_act_assert, source, path="test_examples.py")

    assert [item.assertion.source for item in violations if item.assertion] == expected
    assert len(violations) == len(expected)


@param("src/test_helpers.py", 1)
@param("tests/helpers.py", 0)
def test_arrange_act_assert_matches_test_files(path: str, expected: int) -> None:
    """
    Apply the layout rule to Test Files in any directory.
    """
    source = "def test_helper():\n    return 1\n"
    from engtest.lint import check
    from engtest.lint.defaults import arrange_act_assert

    violations = check(arrange_act_assert, source, path=path)

    assert len(violations) == expected


def test_functions_in_nested_scopes() -> None:
    """
    Visit methods and nested functions at their own source locations.
    """
    source = """\
class Example:
    def method(self):
        async def nested():
            return 1
        return nested
"""
    from engtest.lint import check
    from tests.lint_fixtures import require_short_function

    violations = check(require_short_function, source, path="scopes.py")

    assert [(item.function, item.path, item.line, item.column) for item in violations] == [
        ("method", "scopes.py", 2, 5),
        ("nested", "scopes.py", 3, 9),
    ]


def test_single_line_if_header() -> None:
    """
    Report split if and elif headers while allowing single-line conditions.
    """
    source = "if a: pass\nelif (\n    b\n): pass\nif (\n    c\n): pass\nelif d: pass\n"
    from engtest.lint import check
    from engtest.lint.defaults import single_line_if_header

    violations = check(single_line_if_header, source)

    assert [item.line for item in violations] == [2, 5]


def test_rule_requires_a_supported_source_type() -> None:
    """
    Reject an annotation that compares equal to every source type.
    """
    from engtest import expect_error
    from engtest.lint import rule
    from tests.lint_fixtures import invalid_annotation

    error = expect_error(TypeError, rule, invalid_annotation)

    assert "must be annotated" in str(error)
