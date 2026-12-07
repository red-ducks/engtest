"""
Discover CLI tests from the working directory or a selected directory.
"""

import json
import pathlib
import re

from engtest import param
from integration.cli_support import (
    executed_ids,
    run_engtest,
    temporary_project,
)

DATA = pathlib.Path(__file__).with_name(".data") / "discovery"


def test_recursive_discovery_reports_passes_with_distinct_ids() -> None:
    """
    IDs distinguish identically named tests in different directories.
    Discovery skips helpers and virtual environments.
    """
    with temporary_project(DATA / "recursive-discovery") as root:
        result = run_engtest(root)

        assert result.returncode == 0, result.stderr + result.stdout
        assert sorted(executed_ids(root)) == [
            "nested/test_more.py::test_two",
            "nested/test_runner.py::test_success",
            "test_runner.py::test_success",
        ]
        assert re.search(r"^PASS: 3 tests passed in \d+\.\d{2}s\n$", result.stdout), (
            result.stdout
        )


@param("relative")
@param("absolute")
def test_directory_target_runs_tests_in_its_tree(path_kind: str) -> None:
    """
    Relative and absolute directory targets collect the same subtree.
    """
    with temporary_project(DATA / "directory-target") as root:
        directory = pathlib.Path("tests/unit")
        target = root.resolve() / directory if path_kind == "absolute" else directory
        result = run_engtest(root, str(target))

        assert result.returncode == 0, result.stderr + result.stdout
        assert sorted(executed_ids(root)) == [
            "tests/unit/nested/test_runner.py::test_success",
            "tests/unit/test_runner.py::test_success",
        ]


def test_explicit_hidden_directory_applies_exclusions_to_subdirectories() -> None:
    """
    Selecting a hidden directory starts discovery there.
    """
    with temporary_project(DATA / "hidden-directory") as root:
        result = run_engtest(root, ".fixtures")

        assert result.returncode == 0, result.stderr + result.stdout
        assert executed_ids(root) == [".fixtures/nested/test_runner.py::test_success"]


def test_directory_target_outside_working_directory() -> None:
    """
    An external directory uses absolute test IDs and can import from CWD.
    """
    data = DATA / "external-directory"
    with (
        temporary_project(data / "root") as root,
        temporary_project(data / "external") as external,
    ):
        path = external.resolve() / "test_runner.py"
        result = run_engtest(root, str(path.parent))

        assert result.returncode == 0, result.stderr + result.stdout
        assert executed_ids(root) == [f"{path.as_posix()}::test_success"]


@param()
@param("tests")
def test_discovery_errors_are_reported_alongside_valid_tests(*args: str) -> None:
    """
    A passing test in another file does not mask a discovery error.
    """
    with temporary_project(DATA / "discovery-errors") as root:
        result = run_engtest(root, *args)

        assert result.returncode == 2, result.stderr + result.stdout
        assert executed_ids(root) == ["tests/test_good.py::test_success"]
        assert "test_success" not in result.stdout
        assert "3 discovery errors" in result.stdout
        assert "ERROR tests/test_import.py:" in result.stderr
        assert "ImportError: deliberate import failure" in result.stderr
        assert "ERROR tests/test_syntax.py:" in result.stderr
        assert "SyntaxError:" in result.stderr
        assert "ERROR tests/test_exit.py:" in result.stderr
        assert "SystemExit: 0" in result.stderr
        assert "Traceback (most recent call last)" not in result.stderr
        assert "  Location: tests/test_syntax.py:1" in result.stderr
        traces = [
            json.loads(
                (root / line.removeprefix("  Trace: ")).read_text(encoding="utf-8")
            )
            for line in result.stderr.splitlines()
            if line.startswith("  Trace: ")
        ]
        assert {trace["exceptions"][0]["type"] for trace in traces} == {
            "ImportError",
            "SyntaxError",
            "SystemExit",
        }
