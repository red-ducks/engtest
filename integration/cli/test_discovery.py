"""
Discover CLI tests from the working directory or a selected directory.
"""

import json
import pathlib
import re
import shutil

from engtest import param
from integration.cli_support import (
    PASSING_TEST,
    executed_ids,
    read_run,
    run_engtest,
    temporary_project,
    write,
)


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
        assert sorted(executed_ids(root)) == [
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
        assert executed_ids(root) == [".fixtures/nested/test_runner.py::test_success"]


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
        assert executed_ids(root) == [f"{path.as_posix()}::test_success"]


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


def test_parallel_run_combines_initial_and_worker_discovery_errors() -> None:
    """
    Report one worker import error for two assigned cases alongside completed tests.
    """
    fixture = pathlib.Path(__file__).parent / "data" / "worker-discovery"
    with temporary_project() as root:
        for source in fixture.glob("*.py.txt"):
            shutil.copyfile(source, root / source.stem)

        result = run_engtest(root, "-n", "2", "--seed", "9")

        assert result.returncode == 2, result.stderr + result.stdout
        assert "1 passed, 1 failed, 2 discovery errors" in result.stdout
        assert "ImportError: worker cannot load this file" in result.stderr
        manifest = read_run(root)
        assert [error["path"] for error in manifest["discovery_errors"]] == [
            "test_completed.py::test_unsupported",
            "test_worker.py",
        ]
        assert {test["id"]: test["status"] for test in manifest["tests"]} == {
            "test_completed.py::test_passes": "passed",
            "test_completed.py::test_fails": "failed",
        }
