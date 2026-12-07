"""
Discover, select, and run parameter rows through the installed CLI.
"""

import pathlib

from integration.cli_support import (
    executed_ids,
    run_engtest,
    temporary_project,
)

DATA = pathlib.Path(__file__).with_name(".data") / "parameter-rows"


def test_function_selection_runs_each_parameter_row() -> None:
    """
    Each decorator gets an independent result with an ID in declaration order.
    """
    with temporary_project(DATA / "function-selection") as root:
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
    with temporary_project(DATA / "function-pattern") as root:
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
    with temporary_project(DATA / "invalid-row") as root:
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
    with temporary_project(DATA / "decorated-function") as root:
        result = run_engtest(root)

        assert result.returncode == 0, result.stderr + result.stdout
        assert executed_ids(root) == ["test_math.py::test_cwd[0]"]
