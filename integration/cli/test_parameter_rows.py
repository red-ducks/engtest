"""
Discover, select, and run parameter rows through the installed CLI.
"""

import pathlib
import shutil
from typing import Any

from engtest import param
from integration.cli_support import (
    FAILING_TEST,
    PASSING_TEST,
    executed_ids,
    read_run,
    run_engtest,
    temporary_project,
    write,
)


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
        assert "test_math.py::test_add[1]" in executed_ids(root)
        assert "test_math.py::test_add[2]" in executed_ids(root)
        assert "2 passed, 1 failed" in result.stdout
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
        assert sorted(executed_ids(root)) == [
            "test_math.py::test_add",
            "test_math.py::test_add_with_inputs[0]",
            "test_math.py::test_add_with_inputs[1]",
        ]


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
        assert "test_math.py::test_add[1]" in executed_ids(root)
        assert "test_math.py::test_add[2]" in executed_ids(root)
        assert "test_math.py::test_success" in executed_ids(root)
        assert "3 passed, 0 failed, 1 discovery error" in result.stdout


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
        assert executed_ids(root) == ["test_math.py::test_cwd[0]"]


def _run_mixed_rows(workers: str, target: str) -> dict[str, Any]:
    with temporary_project() as root:
        fixture = pathlib.Path(__file__).parent / "data" / "mixed_rows.py"
        shutil.copyfile(fixture, root / "test_rows.py")

        result = run_engtest(root, "-n", workers, target)

        assert result.returncode == 2, result.stderr + result.stdout
        return read_run(root)


@param("0")
@param("2")
def test_mixed_rows_report_expansion_errors_before_binding_errors(workers: str) -> None:
    """
    Valid siblings retain their decorator IDs when other rows fail to expand or bind.
    """
    function_id = "test_rows.py::test_value"
    run = _run_mixed_rows(workers, function_id)

    expansion, binding = run["discovery_errors"]
    assert expansion["path"] == function_id
    assert expansion["message"] == "a test data glob must be the sole argument to param"
    assert binding["path"] == function_id + "[0]"
    assert binding["message"].startswith("Invalid parameter row:")
    assert sorted((test["id"], test["status"]) for test in run["tests"]) == [
        (function_id + "[2]", "passed"),
        (function_id + "[3]", "passed"),
    ]


@param("0")
@param("2")
def test_selecting_a_valid_row_still_reports_glob_errors(workers: str) -> None:
    """
    Selecting one row filters sibling binding errors while preserving declaration errors.
    """
    run = _run_mixed_rows(workers, "test_rows.py::test_value*[3]")

    assert [(error["path"], error["message"]) for error in run["discovery_errors"]] == [
        (
            "test_rows.py::test_value",
            "a test data glob must be the sole argument to param",
        ),
        (
            "test_rows.py::test_value_again",
            "a test data glob must be the sole argument to param",
        ),
    ]
    assert sorted((test["id"], test["status"]) for test in run["tests"]) == [
        ("test_rows.py::test_value[3]", "passed"),
        ("test_rows.py::test_value_again[3]", "passed"),
    ]
