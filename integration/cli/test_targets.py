"""
Select test files and functions and report invalid or empty selections.
"""

import re

from engtest import param
from integration.cli_support import (
    ADDITION_TEST,
    FAILING_TEST,
    PASSING_TEST,
    run_engtest,
    temporary_project,
    write,
)


def test_file_selection_reports_only_the_selected_file() -> None:
    """
    File selection skips imports from other test files.
    The report includes module-level tests from the selected file.
    """
    with temporary_project() as root:
        write(
            root,
            "tests/test_runner.py",
            PASSING_TEST,
            FAILING_TEST,
            "def test_exception():\n    raise RuntimeError('unexpected')\n",
            "class TestExample:\n    def test_method(self):\n        assert False\n",
        )
        write(root, "test_other.py", "raise RuntimeError('unselected module')\n")

        result = run_engtest(root, "tests/test_runner.py", "--seed", "12345")

        assert result.returncode == 1, result.stderr + result.stdout
        assert "Seed: 12345" in result.stdout
        assert re.search(r"× tests\s+2 failed\s+1 passed", result.stdout), result.stdout
        assert "2 failed · 1 passed" in result.stdout
        assert "RuntimeError: unexpected" in result.stdout
        assert "test_method" not in result.stdout


def test_function_selection_reports_only_the_selected_failure() -> None:
    """
    A function selector reports a focused diagnostic for the selected failure.
    The other functions in the file are skipped.
    """
    with temporary_project() as root:
        write(
            root,
            "tests/test_runner.py",
            PASSING_TEST,
            "def test_failure():",
            "    from types import SimpleNamespace",
            "    order = SimpleNamespace(total=100)",
            "    assert order.total == 80",
        )

        result = run_engtest(root, "tests/test_runner.py::test_failure")

        assert result.returncode == 1, result.stderr + result.stdout
        assert re.search(r"× test_failure\s+\d+ms", result.stdout), result.stdout
        assert "tests/test_runner.py:7" in result.stdout
        assert "Assertion failed" in result.stdout
        assert "assert order.total == 80" in result.stdout
        assert "^^^^^^^^^^^^^^^^^" in result.stdout
        assert re.search(r"Expected\s+80", result.stdout), result.stdout
        assert re.search(r"Received\s+100", result.stdout), result.stdout
        assert "engtest tests/test_runner.py::test_failure" in result.stdout
        assert "Traceback (most recent call last)" not in result.stdout
        assert re.search(r"(?m)^1 failed\s+\d+\.\d+s$", result.stdout), result.stdout


@param("*", 1, "1 failed · 1 passed")
@param("*add*tion", 0, "1 passed")
def test_function_pattern_supports_leading_and_multiple_wildcards(
    pattern: str, code: int, summary: str
) -> None:
    """
    A pattern can match the whole file or constrain parts of a name.
    """
    with temporary_project() as root:
        write(root, "test_math.py", ADDITION_TEST, FAILING_TEST)

        result = run_engtest(root, f"test_math.py::{pattern}")

        assert result.returncode == code, result.stderr + result.stdout
        assert re.search(rf"(?m)^{summary}\s+\d+\.\d+s$", result.stdout), result.stdout


@param("test_addition")
@param("test_add*")
def test_function_selection_skips_non_string_module_keys(pattern: str) -> None:
    """
    A module can contain globals that cannot be Python function names.
    """
    with temporary_project() as root:
        write(root, "test_math.py", "globals()[1] = None\n", ADDITION_TEST)

        result = run_engtest(root, f"test_math.py::{pattern}")

        assert result.returncode == 0, result.stderr + result.stdout
        assert re.search(r"(?m)^1 passed\s+\d+\.\d+s$", result.stdout), result.stdout


@param()
@param("empty")
@param("test_empty.py")
@param("test_empty.py::test_missing")
def test_empty_selections_exit_with_no_tests(*args: str) -> None:
    """
    An empty suite, directory, class-only file, or absent function exits with code 5.
    """
    with temporary_project() as root:
        write(
            root,
            "test_empty.py",
            "class TestExample:\n    def test_method(self): pass\n",
        )
        (root / "empty").mkdir()
        result = run_engtest(root, *args)

        assert result.returncode == 5, result.stderr + result.stdout
        message = f"No tests found for {args[0]}" if args else "No tests found"
        assert message in result.stdout


@param("test_missing*")
@param("test_Add*")
@param("add*")
def test_unmatched_function_patterns_exit_with_no_tests(pattern: str) -> None:
    with temporary_project() as root:
        write(root, "test_math.py", ADDITION_TEST)

        result = run_engtest(root, f"test_math.py::{pattern}")

        assert result.returncode == 5, result.stderr + result.stdout
        assert "No tests found" in result.stdout


@param("test_missing.py")
@param("missing_directory")
@param("test_math.py::")
@param("test_math.py::test_?*")
@param("test_math.py::test_[a]*")
@param("test_math.py::test_add*[0]")
@param("test_*.py::test_add*")
@param("test_directory.py::test_addition")
@param("test_directory.py::test_add*")
def test_invalid_targets_exit_with_an_error(target: str) -> None:
    """
    Missing paths and invalid function selectors exit with code 2.
    """
    with temporary_project() as root:
        write(root, "test_math.py", ADDITION_TEST)
        write(root, "test_directory.py/test_math.py", ADDITION_TEST)

        result = run_engtest(root, target, "--seed", "12345")

        assert result.returncode == 2, result.stderr + result.stdout
        assert "ERROR " in result.stderr
        assert "Seed: 12345" in result.stdout
