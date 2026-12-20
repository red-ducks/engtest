"""
Check the grouping of module-level functions in Test Files.
"""

from engtest import param

# --- Tests ---


@param("def test_pass(): pass")
@param("def test_ok():\n    def nested(): expect_error(KeyError, f)\n    other.expect_error()")
@param("class Example:\n    def method(self): pass")
@param('text = """\n# --- Tests ---\n"""\ndef test_ok(): pass  # --- Helpers ---')
@param(
    "# --- Helpers ---\ndef helper(): pass\n# --- Tests ---\ndef test_ok(): pass\n# --- Failures ---\ndef test_exit(): pass"
)
@param("# --- Helpers ---\ndef helper(): pass")
@param("# --- Helpers ---\ndef helper(): pass\n# --- Tests ---\n@param(1)\ndef test_pass(x): pass")
@param("# --- Failures ---\ndef test_exit_code(): assert code == 1")
@param("# --- Tests ---\ndef test_pass(): pass\n# --- Failures ---\ndef test_failed(): expect_error(ValueError, f)")
@param(
    "# --- Helpers ---\ndef helper(): pass\n# --- Failures ---\ndef test_failed(): engtest.expect_error(KeyError, f)"
)
def test_accepted_sections(source: str) -> None:
    """
    Omit absent groups and let authors mark failure checks without expect_error.
    """
    from engtest.lint import check
    from engtest.lint.defaults import test_file_sections

    assert check(test_file_sections, source, path="test_example.py") == []


def test_non_test_file() -> None:
    """
    Ignore helpers outside Test Files even in the tests directory.
    """
    from engtest.lint import check
    from engtest.lint.defaults import test_file_sections

    assert check(test_file_sections, "def helper(): pass", path="tests/helpers.py") == []


# --- Failures ---


@param("# --- Helpers ----\ndef helper(): pass", "Place helper under # --- Helpers ---")
@param("@decorator\n# --- Helpers ---\ndef helper(): pass", "Move # --- Helpers --- before decorators on helper")
@param(
    "# --- Helpers ---\n@a\n# --- Helpers ---\ndef helper(): pass", "Move # --- Helpers --- before decorators on helper"
)
@param(
    "# --- Helpers ---\n@a\n# --- Tests ---\n@b\ndef helper(): pass", "Move # --- Tests --- before decorators on helper"
)
@param("def helper(): pass", "Place helper under # --- Helpers ---")
@param("def test_bad(): expect_error(ValueError, f)", "Place test_bad under # --- Failures ---")
@param("def test_bad(): engtest.expect_error(ValueError, f)", "Place test_bad under # --- Failures ---")
@param("# --- Helpers ---\ndef helper(): pass\ndef test_ok(): pass", "Place test_ok under # --- Tests ---")
@param("def test_ok(): pass\n# --- Failures ---\ndef test_bad(): pass", "Place test_ok under # --- Tests ---")
def test_missing_heading(source: str, message: str) -> None:
    """
    Require a section for each group in any Test File.
    """
    from engtest.lint import check
    from engtest.lint.defaults import test_file_sections

    violations = check(test_file_sections, source, path="src/test_example.py")

    assert [item.message for item in violations] == [message]


@param("# --- Tests ---\ndef test_ok(): pass", "Omit # --- Tests --- for ordinary tests alone")
@param("# --- Helpers ---\ndef helper(): pass\n# --- Tests ---", "Remove empty # --- Tests ---")
@param("# --- Tests ---\n# --- Failures ---\ndef test_bad(): pass", "Remove empty # --- Tests ---")
@param("# --- Helpers ---\ndef a(): pass\n# --- Helpers ---\ndef b(): pass", "Repeated # --- Helpers ---")
@param("# --- Failures ---\ndef test_bad(): pass\n# --- Helpers ---\ndef a(): pass", "Misplaced # --- Helpers ---")
def test_invalid_sections(source: str, message: str) -> None:
    """
    Identify redundant, empty, repeated and out-of-order headings.
    """
    from engtest.lint import check
    from engtest.lint.defaults import test_file_sections

    violations = check(test_file_sections, source, path="test_example.py")

    assert [item.message for item in violations] == [message]
