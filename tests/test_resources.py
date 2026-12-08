"""
Verify explicit resources through the normal collection and execution path.
"""

import contextlib
import json
import pathlib
import shutil
import tempfile
from typing import assert_type

from engtest import Test, param
from engtest.capture import CapturedOutput, capture_output
from engtest.diagnostics import write_diagnostics
from engtest.discovery import discover
from engtest.execution import RunResult, run_tests
from engtest.parallel import run_parallel
from engtest.reporting import report

DATA = pathlib.Path(__file__).parent / "data"


def test_parameter_rows_acquire_and_release_isolated_resources() -> None:
    """
    The runner supplies the context and each row cleans up its own resources.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        shutil.copyfile(DATA / "test_resource_project.py.txt", root / "test_project.py")

        selected = discover(root, "test_project.py::test_resources[1]")
        assert [case.id for case in selected.tests] == [
            "test_project.py::test_resources[1]"
        ]
        assert not selected.errors
        assert not any(result.failed for result in run_tests(selected.tests, seed=None))
        discovery = discover(root)
        assert not discovery.errors, discovery.errors
        results = run_tests(discovery.tests, seed=None)

    assert len(results) == 4
    assert not any(result.failed for result in results), results


@param(1)
@param(2)
def test_failures_preserve_assertion_and_report_each_cleanup(workers: int) -> None:
    """
    Report cleanup errors in order and keep assertion details and all traces.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        shutil.copyfile(
            DATA / "test_resource_failures.py.txt", root / "test_project.py"
        )
        discovery = discover(root)
        assert not discovery.errors, discovery.errors
        if workers == 2:
            results = run_parallel(root, None, discovery, seed=None, workers=workers)
        else:
            results = run_tests(discovery.tests, seed=None)
        assert not discovery.errors, discovery.errors
        run = RunResult(root, None, None, 0.0, results, [], CapturedOutput())
        paths = write_diagnostics(run)
        with capture_output() as output:
            report(run, paths)

        assert (root / "cleanup.txt").read_text(encoding="utf-8").splitlines() == [
            "inner cleanup saw body failed",
            "outer cleanup saw body failed",
        ]
        temp_path = pathlib.Path((root / "directory.txt").read_text(encoding="utf-8"))
        assert not temp_path.exists()
        trace = json.loads((root / paths.tests[1]).read_text(encoding="utf-8"))
        assert trace["exceptions"][0]["type"] == "AssertionError"
        assert "suppressor saw AssertionError: body failed" in trace["stdout"]
        assert [
            failure["exceptions"][0]["message"] for failure in trace["cleanup_failures"]
        ] == ["inner cleanup", "outer cleanup"]
        assert all(failure["traceback"] for failure in trace["cleanup_failures"])
        shared = json.loads((root / paths.tests[3]).read_text(encoding="utf-8"))
        assert [
            failure["exceptions"][0]["frames"][-1]["function"]
            for failure in shared["cleanup_failures"]
        ] == ["inner", "outer"]

    assert "4 failed" in output.stdout
    assert "ValueError: acquisition failed" in output.stdout
    assert "Assertion: assert" in output.stdout
    assert "RuntimeError: only cleanup" in output.stdout
    assert output.stdout.index("body failed") < output.stdout.index("inner cleanup")
    assert output.stdout.index("inner cleanup") < output.stdout.index("outer cleanup")


def test_resource_values_are_typed(context: Test) -> None:
    """
    The context manager determines the inferred type of its entered value.
    """
    assert_type(context.use(contextlib.nullcontext("value")), str)
    assert_type(context.use(contextlib.nullcontext({"value": 1})), dict[str, int])
    assert_type(context.temp_dir(), pathlib.Path)


def test_context_declarations_and_invalid_rows() -> None:
    """
    Reject unsupported context placement and validate remaining row arguments.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        project = root / "test_project.py"
        shutil.copyfile(DATA / "test_resource_declarations.py.txt", project)

        misplaced = discover(root, "test_project.py::test_misplaced")
        (error,) = misplaced.errors
        assert "first positional or keyword-only" in error.message

        rows = discover(root, "test_project.py::test_rows")
        (error,) = rows.errors
        assert "Invalid parameter row" in error.message
        assert "value" in error.message
        (result,) = run_tests(rows.tests, seed=None)
        assert not result.failed


def test_interruption_releases_resources() -> None:
    """
    Preserve KeyboardInterrupt and release resources before it propagates.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        shutil.copyfile(
            DATA / "test_resource_declarations.py.txt", root / "test_project.py"
        )
        discovery = discover(root, "test_project.py::test_interrupt")
        assert not discovery.errors
        try:
            run_tests(discovery.tests, seed=None)
        except KeyboardInterrupt:
            temp_path = pathlib.Path(
                (root / "directory.txt").read_text(encoding="utf-8")
            )
            assert not temp_path.exists()
        else:
            raise AssertionError("Expected KeyboardInterrupt to propagate")
