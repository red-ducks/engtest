"""
Select test files and functions and report invalid or empty selections.
"""

import pathlib

from engtest import param
from integration.cli_support import (
    executed_ids,
    run_engtest,
    temporary_project,
)

DATA = pathlib.Path(__file__).with_name(".data") / "targets"


def test_file_selection_reports_only_the_selected_file() -> None:
    """
    File selection skips imports from other test files.
    The report includes module-level tests from the selected file.
    """
    with temporary_project(DATA / "file-selection") as root:
        result = run_engtest(root, "tests/test_runner.py", "--seed", "12345")

        assert result.returncode == 1, result.stderr + result.stdout
        assert "Seed: 12345" in result.stdout
        assert "test_success" not in result.stdout
        assert "tests/test_runner.py::test_success" in executed_ids(root)
        assert "1 passed, 2 failed" in result.stdout
        assert "RuntimeError: unexpected" in result.stdout
        assert "test_method" not in result.stdout


def test_function_selection_reports_only_the_selected_failure() -> None:
    """
    A function selector reports the selected failure and a reference to its traceback.
    The other functions in the file are skipped.
    """
    with temporary_project(DATA / "function-selection") as root:
        result = run_engtest(root, "tests/test_runner.py::test_failure")

        assert result.returncode == 1, result.stderr + result.stdout
        assert "FAIL tests/test_runner.py::test_failure" in result.stdout
        assert "Traceback (most recent call last)" not in result.stdout
        assert "Trace: .engtest/runs/" in result.stdout
        assert "Assertion: assert False" in result.stdout
        assert "Message: deliberate failure" in result.stdout
        assert "0 passed, 1 failed" in result.stdout
        assert "test_success" not in result.stdout


@param("*", ["test_math.py::test_addition", "test_math.py::test_success"])
@param("*add*tion", ["test_math.py::test_addition"])
def test_function_pattern_supports_leading_and_multiple_wildcards(
    pattern: str, expected: list[str]
) -> None:
    """
    A pattern can match the whole file or constrain parts of a name.
    """
    with temporary_project(DATA / "function-wildcards") as root:
        result = run_engtest(root, f"test_math.py::{pattern}")

        assert result.returncode == 0, result.stderr + result.stdout
        assert sorted(executed_ids(root)) == expected


@param("test_addition")
@param("test_add*")
def test_function_selection_skips_non_string_module_keys(pattern: str) -> None:
    """
    A module can contain globals that cannot be Python function names.
    """
    with temporary_project(DATA / "non-string-globals") as root:
        result = run_engtest(root, f"test_math.py::{pattern}")

        assert result.returncode == 0, result.stderr + result.stdout
        assert executed_ids(root) == ["test_math.py::test_addition"]


@param()
@param("empty")
@param("test_empty.py")
@param("test_empty.py::test_missing")
def test_empty_selections_exit_with_no_tests(*args: str) -> None:
    """
    An empty suite, directory, class-only file, or absent function exits with code 5.
    """
    with temporary_project(DATA / "empty-selection") as root:
        (root / "empty").mkdir()
        result = run_engtest(root, *args)

        assert result.returncode == 5, result.stderr + result.stdout
        message = f"No tests found for {args[0]}" if args else "No tests found"
        assert message in result.stdout


@param("test_missing*")
@param("test_Add*")
@param("add*")
def test_unmatched_function_patterns_exit_with_no_tests(pattern: str) -> None:
    with temporary_project(DATA / "unmatched-patterns") as root:
        result = run_engtest(root, f"test_math.py::{pattern}")

        assert result.returncode == 5, result.stderr + result.stdout
        assert "No tests found" in result.stdout


@param("test_missing.py")
@param("missing_directory")
@param("test_math.py::")
@param("test_math.py::test_?*")
@param("test_math.py::test_[a]*")
@param("test_*.py::test_add*")
@param("test_directory.py::test_addition")
@param("test_directory.py::test_add*")
def test_invalid_targets_exit_with_an_error(target: str) -> None:
    """
    Missing paths and invalid function selectors exit with code 2.
    """
    with temporary_project(DATA / "invalid-targets") as root:
        result = run_engtest(root, target)

        assert result.returncode == 2, result.stderr + result.stdout
        assert "ERROR " in result.stderr
        assert "Replay: engtest -- " in result.stdout
        assert "  Trace: .engtest/runs/" in result.stderr
        assert "Seed:" not in result.stdout
