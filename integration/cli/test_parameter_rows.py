"""
Discover, select, and run parameter rows through the installed CLI.
"""

import re
import shlex

from integration.cli_support import (
    FAILING_TEST,
    PASSING_TEST,
    run_engtest,
    temporary_project,
    write,
)


def test_function_selection_runs_each_parameter_row() -> None:
    """
    Each decorator gets an independent result with an ID in declaration order.
    """
    with temporary_project() as root:
        path = "tests for accounts/test_basic_mathematics.py"
        write(
            root,
            path,
            """from engtest import param

@param(1, 2, 4)
@param(2, 3, 5)
@param(0, 0, 0)
def test_add(a: int, b: int, expected: int):
    assert a + b == expected
""",
            PASSING_TEST,
        )

        result = run_engtest(root, f"{path}::test_add", "--seed", "12345", width=28)

        assert result.returncode == 1, result.stderr + result.stdout
        assert result.stderr == ""
        assert "× test_add[0]" in result.stdout
        assert "1 failed · 2 passed" in result.stdout
        assert "test_success" not in result.stdout

        command = next(
            line.strip()
            for line in result.stdout.splitlines()
            if line.strip().startswith("engtest ")
        )
        executable, *args = shlex.split(command)
        assert executable == "engtest"
        assert args == [f"{path}::test_add[0]"]
        rerun = run_engtest(root, *args)
        assert rerun.returncode == 1, rerun.stderr + rerun.stdout
        assert re.search(r"(?m)^1 failed\s+\d+\.\d+s$", rerun.stdout), rerun.stdout
        assert "passed" not in rerun.stdout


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
        assert re.search(r"(?m)^3 passed\s+\d+\.\d+s$", result.stdout), result.stdout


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
        assert "3 passed · 1 discovery error" in result.stdout

        rerun = run_engtest(root, "test_math.py::test_add[2]")
        assert rerun.returncode == 0, rerun.stderr + rerun.stdout
        assert re.search(r"(?m)^1 passed\s+\d+\.\d+s$", rerun.stdout), rerun.stdout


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
        assert re.search(r"(?m)^1 passed\s+\d+\.\d+s$", result.stdout), result.stdout
