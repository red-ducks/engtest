"""
Exercise the installed command in isolated project directories.
"""

import pathlib
import re

from engtest import param
from integration.cli_support import run_engtest, temporary_project, write

# ---- Helpers ----

ADDITION_TEST = "def test_addition():\n    assert 1 + 2 == 3\n"
PASSING_TEST = "def test_success():\n    assert True\n"
FAILING_TEST = "def test_failure():\n    assert False, 'deliberate failure'\n"
PASS_ID_PATTERN = re.compile(r"^PASS (\S+)", re.MULTILINE)


# ---- Tests ----


def test_recursive_discovery_reports_passes_with_distinct_ids() -> None:
    """
    IDs distinguish identically named tests in different directories.
    Discovery skips helpers and virtual environments.
    """
    with temporary_project() as root:
        write(root, "test_runner.py", PASSING_TEST)
        write(root, "nested/test_runner.py", PASSING_TEST)
        write(root, "nested/test_more.py", "def test_two():\n    assert True\n")
        write(root, "helper.py", "raise RuntimeError('not a test module')\n")
        write(
            root, ".venv/test_ignored.py", "raise RuntimeError('not a project test')\n"
        )

        result = run_engtest(root)

        assert result.returncode == 0, result.stderr + result.stdout
        assert sorted(PASS_ID_PATTERN.findall(result.stdout)) == [
            "nested/test_more.py::test_two",
            "nested/test_runner.py::test_success",
            "test_runner.py::test_success",
        ]
        assert re.search(r"3 passed, 0 failed.* in \d+\.\d+s", result.stdout), (
            result.stdout
        )


@param("relative")
@param("absolute")
def test_directory_target_runs_tests_in_its_tree(path_kind: str) -> None:
    """
    Relative and absolute directory targets collect the same subtree.
    """
    with temporary_project() as root:
        write(root, "tests/unit/test_runner.py", PASSING_TEST)
        write(root, "tests/unit/nested/test_runner.py", PASSING_TEST)
        write(root, "tests/unit/helper.py", "raise RuntimeError('not a test file')")
        write(
            root, "tests/other/test_runner.py", "raise RuntimeError('outside target')"
        )
        write(root, "test_runner.py", "raise RuntimeError('outside target')")

        directory = pathlib.Path("tests/unit")
        target = root.resolve() / directory if path_kind == "absolute" else directory
        result = run_engtest(root, str(target))

        assert result.returncode == 0, result.stderr + result.stdout
        assert sorted(PASS_ID_PATTERN.findall(result.stdout)) == [
            "tests/unit/nested/test_runner.py::test_success",
            "tests/unit/test_runner.py::test_success",
        ]


def test_explicit_hidden_directory_applies_exclusions_to_subdirectories() -> None:
    """
    Selecting a hidden directory starts discovery there.
    """
    with temporary_project() as root:
        write(root, ".fixtures/nested/test_runner.py", PASSING_TEST)
        write(root, ".fixtures/env/pyvenv.cfg", "")
        for directory in (".hidden", "__pycache__", "env"):
            write(
                root,
                f".fixtures/{directory}/test_ignored.py",
                "raise RuntimeError('excluded directory')",
            )

        result = run_engtest(root, ".fixtures")

        assert result.returncode == 0, result.stderr + result.stdout
        assert PASS_ID_PATTERN.findall(result.stdout) == [
            ".fixtures/nested/test_runner.py::test_success"
        ]


def test_directory_target_outside_working_directory() -> None:
    """
    An external directory uses absolute test IDs and can import from CWD.
    """
    with temporary_project() as root:
        write(root, "suite_helper.py", "value = 42")
        with temporary_project() as external:
            path = external.resolve() / "test_runner.py"
            path.write_text(
                "from suite_helper import value\n"
                "def test_success():\n"
                "    assert value == 42\n",
                encoding="utf-8",
            )
            result = run_engtest(root, str(path.parent))

        assert result.returncode == 0, result.stderr + result.stdout
        assert f"PASS {path.as_posix()}::test_success" in result.stdout


def test_help_lists_directory_targets() -> None:
    """
    The command's help describes directory targets and function patterns.
    """
    with temporary_project() as root:
        result = run_engtest(root, "--help")

        assert result.returncode == 0, result.stderr
        assert "DIR | FILE[::FUNCTION_PATTERN]" in result.stdout
        assert "directory to search recursively" in result.stdout


def test_reported_seed_replays_execution_order() -> None:
    """
    Passing the printed seed replays the order of an unseeded run.
    """
    with temporary_project() as root:
        write(
            root,
            "test_math.py",
            ADDITION_TEST,
            "def test_division():\n    assert 6 // 2 == 3\n",
            "def test_subtraction():\n    assert 5 - 2 == 3\n",
        )

        result = run_engtest(root)
        seed = re.search(r"^Seed: (\d+)$", result.stdout, re.MULTILINE)
        if seed is None:
            raise AssertionError(f"Missing seed in runner output:\n{result.stdout}")
        replay = run_engtest(root, "--seed", seed[1])

        assert result.returncode == 0, result.stderr + result.stdout
        assert replay.returncode == 0, replay.stderr + replay.stdout
        original_order = PASS_ID_PATTERN.findall(result.stdout)
        assert len(original_order) == 3
        assert PASS_ID_PATTERN.findall(replay.stdout) == original_order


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
        assert "PASS tests/test_runner.py::test_success" in result.stdout
        assert "1 passed, 2 failed" in result.stdout
        assert "RuntimeError: unexpected" in result.stdout
        assert "test_method" not in result.stdout


def test_function_selection_reports_only_the_selected_failure() -> None:
    """
    A function selector reports the selected failure and its traceback.
    The other functions in the file are skipped.
    """
    with temporary_project() as root:
        write(root, "tests/test_runner.py", PASSING_TEST, FAILING_TEST)

        result = run_engtest(root, "tests/test_runner.py::test_failure")

        assert result.returncode == 1, result.stderr + result.stdout
        assert "FAIL tests/test_runner.py::test_failure" in result.stdout
        assert "Traceback (most recent call last)" in result.stdout
        assert "AssertionError: deliberate failure" in result.stdout
        assert "0 passed, 1 failed" in result.stdout
        assert "test_success" not in result.stdout


def test_function_selection_runs_each_parameter_row() -> None:
    """
    Each decorator gets an independent result with an ID in declaration order.
    """
    with temporary_project() as root:
        write(
            root,
            "test_math.py",
            """from engtest import param

@param(1, 2, 4)
@param(2, 3, 5)
@param(0, 0, 0)
def test_add(a: int, b: int, expected: int):
    assert a + b == expected
""",
            PASSING_TEST,
        )

        result = run_engtest(root, "test_math.py::test_add", "--seed", "12345")

        assert result.returncode == 1, result.stderr + result.stdout
        assert result.stderr == ""
        assert "FAIL test_math.py::test_add[0]" in result.stdout
        assert "PASS test_math.py::test_add[1]" in result.stdout
        assert "PASS test_math.py::test_add[2]" in result.stdout
        assert "2 passed, 1 failed, 0 discovery errors" in result.stdout
        assert "test_success" not in result.stdout


def test_function_pattern_runs_matching_functions_and_parameter_rows() -> None:
    """
    A wildcard matches function names in the selected file and runs every
    parameter row for each match.
    """
    with temporary_project() as root:
        write(
            root,
            "test_math.py",
            """from engtest import param

def test_add():
    assert 1 + 2 == 3

@param(1, 2, 3)
@param(-2, 5, 3)
def test_add_with_inputs(a, b, expected):
    assert a + b == expected
""",
            FAILING_TEST,
        )
        write(root, "test_other.py", "raise RuntimeError('unselected module')\n")

        result = run_engtest(root, "test_math.py::test_add*")

        assert result.returncode == 0, result.stderr + result.stdout
        assert sorted(PASS_ID_PATTERN.findall(result.stdout)) == [
            "test_math.py::test_add",
            "test_math.py::test_add_with_inputs[0]",
            "test_math.py::test_add_with_inputs[1]",
        ]


@param("*", ["test_math.py::test_addition", "test_math.py::test_success"])
@param("*add*tion", ["test_math.py::test_addition"])
def test_function_pattern_supports_leading_and_multiple_wildcards(
    pattern: str, expected: list[str]
) -> None:
    """
    A pattern can match the whole file or constrain parts of a name.
    """
    with temporary_project() as root:
        write(root, "test_math.py", ADDITION_TEST, PASSING_TEST)

        result = run_engtest(root, f"test_math.py::{pattern}")

        assert result.returncode == 0, result.stderr + result.stdout
        assert sorted(PASS_ID_PATTERN.findall(result.stdout)) == expected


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
        assert PASS_ID_PATTERN.findall(result.stdout) == ["test_math.py::test_addition"]


def test_invalid_parameter_row_preserves_valid_rows_and_their_ids() -> None:
    """
    A binding error is reported at discovery, and valid rows still run.
    """
    with temporary_project() as root:
        write(
            root,
            "test_math.py",
            """from engtest import param

@param(2, 3, 4)
@param()
@param(5, 6)
def test_add(a=2, b=3, /):
    assert a + b in (5, 11)
""",
            PASSING_TEST,
        )

        result = run_engtest(root)

        assert result.returncode == 2, result.stderr + result.stdout
        assert (
            "ERROR test_math.py::test_add[0]: Invalid parameter row:" in result.stderr
        )
        assert "PASS test_math.py::test_add[1]" in result.stdout
        assert "PASS test_math.py::test_add[2]" in result.stdout
        assert "PASS test_math.py::test_success" in result.stdout
        assert "3 passed, 0 failed, 1 discovery errors" in result.stdout


def test_parameter_binding_uses_the_decorated_function() -> None:
    """
    A decorator can supply an argument when the runner calls the test.
    """
    with temporary_project() as root:
        write(
            root,
            "test_math.py",
            """import os
from unittest.mock import patch

from engtest import param

@param()
@patch("os.getcwd")
def test_cwd(mock_getcwd):
    assert os.getcwd is mock_getcwd
""",
        )

        result = run_engtest(root)

        assert result.returncode == 0, result.stderr + result.stdout
        assert "PASS test_math.py::test_cwd[0]" in result.stdout


@param()
@param("tests")
def test_discovery_errors_are_reported_alongside_valid_tests(*args: str) -> None:
    """
    A passing test in another file does not mask a discovery error.
    """
    with temporary_project() as root:
        write(root, "tests/test_good.py", PASSING_TEST)
        write(
            root,
            "tests/test_import.py",
            "raise ImportError('deliberate import failure')\n",
        )
        write(root, "tests/test_syntax.py", "def test_invalid(\n")
        write(root, "tests/test_exit.py", "raise SystemExit(0)\n")

        result = run_engtest(root, *args)

        assert result.returncode == 2, result.stderr + result.stdout
        assert "PASS tests/test_good.py::test_success" in result.stdout
        assert "3 discovery errors" in result.stdout
        assert "ERROR tests/test_import.py:" in result.stderr
        assert "ImportError: deliberate import failure" in result.stderr
        assert "ERROR tests/test_syntax.py:" in result.stderr
        assert "SyntaxError:" in result.stderr
        assert "ERROR tests/test_exit.py:" in result.stderr
        assert "SystemExit: 0" in result.stderr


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

        result = run_engtest(root, target)

        assert result.returncode == 2, result.stderr + result.stdout
        assert "ERROR " in result.stderr


def test_non_integer_seed_exits_with_a_usage_error() -> None:
    """
    A non-integer seed is a usage error, so stderr identifies --seed.
    """
    with temporary_project() as root:
        result = run_engtest(root, "--seed", "abc")

        assert result.returncode == 2, result.stderr + result.stdout
        assert "--seed" in result.stderr


def test_system_exit_cannot_report_success() -> None:
    """
    A test raising SystemExit(0) still makes the CLI exit with code 1.
    """
    with temporary_project() as root:
        write(root, "test_exit.py", "def test_exit():\n    raise SystemExit(0)\n")

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        assert "SystemExit: 0" in result.stdout
        assert "0 passed, 1 failed" in result.stdout
