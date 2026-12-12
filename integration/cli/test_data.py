"""
Exercise test data through the installed CLI.
"""

import json
import shutil
from pathlib import Path
from typing import Any

from engtest import data, param
from integration.cli_support import (
    executed_ids,
    read_run,
    run_engtest,
    write,
)


@param("0")
@param("2")
def test_tempdirs_are_removed_after_each_case(workers: str) -> None:
    """
    Successful and failed rows leave their original inputs and no temporary roots.
    """
    root = data.tempdir()
    fixture = Path(__file__).parent / "data" / "tempdir_lifecycle.py"
    shutil.copyfile(fixture, root / "test_project.py")
    write(root, "testdata/nested/input.txt", "original")

    result = run_engtest(root, "-n", workers)

    assert result.returncode == 1, result.stderr + result.stdout
    assert "1 passed" in result.stdout and "1 failed" in result.stdout
    assert "deliberate failure after creating temporary directories" in result.stdout
    roots = [
        Path(path)
        for marker in ("roots-False.txt", "roots-True.txt")
        for path in (root / marker).read_text(encoding="utf-8").splitlines()
    ]
    assert len(set(roots)) == 4
    assert all(not path.exists() for path in roots)
    original = root / "testdata/nested/input.txt"
    assert original.read_text(encoding="utf-8") == "original"
    trace_path = next(root.glob(".engtest/runs/*/f*.json"))
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    assert trace["data_files"] == [str(original.resolve())]
    assert 'assert False, "deliberate failure' in trace["traceback"]


@param("0")
@param("2")
def test_only_the_failed_rows_data_paths_appear_in_its_trace(workers: str) -> None:
    """
    Serial and parallel failure traces list only the relevant inputs.
    """
    root = data.tempdir("projects/trace-isolation")
    # Give invalid source a discoverable name only in the copied project.
    raw_input = root / "tests/parser/testdata/test_raw_input.py.txt"
    raw_input.rename(raw_input.with_suffix(""))

    result = run_engtest(root, "-n", workers, "--seed", "9")

    assert result.returncode == 1, result.stderr + result.stdout
    assert result.stderr == ""
    assert "data_files" not in result.stdout
    assert "3 failed" in result.stdout
    traces = {name: trace["data_files"] for name, trace in _failure_traces(root).items()}
    assert traces == {
        "tests/parser/test_parser.py::test_parse[bad.txt]": [
            str((root / "tests/parser/testdata/inputs/bad.txt").resolve()),
            str((root / "tests/testdata/format.txt").resolve()),
        ],
        "tests/parser/test_parser.py::test_case[basic]": [
            str((root / "tests/parser/testdata/cases/basic/expected.txt").resolve()),
        ],
        "tests/parser/test_parser.py::test_other": [
            str((root / "tests/parser/testdata/other.txt").resolve()),
        ],
    }
    assert (root / "tests/parser/testdata/inputs/bad.txt").read_text() == "bad"


def test_data_resolves_from_the_test_file_when_launched_elsewhere() -> None:
    """
    Resolve local and shared files independently of the working directory.
    """
    root = data.tempdir("projects/outside-cwd")

    result = run_engtest(root, "-n", "2", "project/tests/parser")

    assert result.returncode == 0, result.stderr + result.stdout
    assert executed_ids(root) == [
        "project/tests/parser/test_parser.py::test_parse[alpha.txt]",
        "project/tests/parser/test_parser.py::test_parse[βeta.txt]",
    ]


@param("test_parse[sub/a[1].json]", "0", ["test_parse[sub/a[1].json]"])
@param("test_case[second]", "0", ["test_case[second]"])
@param("test_explicit[1]", "0", ["test_explicit[1]"])
@param(
    "test_parse*[sub/a[1].json]",
    "0",
    ["test_parse[sub/a[1].json]", "test_parse_again[sub/a[1].json]"],
)
@param(
    "test_parse*[sub/a[1].json]",
    "2",
    ["test_parse[sub/a[1].json]", "test_parse_again[sub/a[1].json]"],
)
def test_selects_exact_row_of_each_matching_function(suffix: str, workers: str, expected: list[str]) -> None:
    """
    Exact row labels select one row per matching function in either execution mode.
    """
    root = data.tempdir("projects/row-selection")
    target = f"./test_parser.py::{suffix}"

    result = run_engtest(root, "-n", workers, target)

    assert result.returncode == 0, result.stderr + result.stdout
    assert sorted(executed_ids(root)) == [f"test_parser.py::{name}" for name in expected]
    assert read_run(root)["target"] == target


def test_invalid_data_globs_are_discovery_errors() -> None:
    """
    Attribute each invalid glob to its Test Function and run the valid sibling.
    """
    root = data.tempdir()
    fixture = Path(__file__).parent / "data" / "invalid_globs.py.txt"
    shutil.copyfile(fixture, root / "test_data.py")
    write(root, "testdata/folder/entry.json", "42")
    write(root, "testdata/fixture.txt", "fixture")
    expected = {
        "test_missing": ("missing/*.json", "glob matched no file entries"),
        "test_file": ("fixture.txt", "glob matched no entries of type directory"),
        "test_folder": ("folder", "glob matched no entries of type file"),
    }

    result = run_engtest(root)

    assert result.returncode == 2, result.stderr + result.stdout
    assert executed_ids(root) == ["test_data.py::test_valid"]
    errors = read_run(root)["discovery_errors"]
    assert len(errors) == len(expected)
    messages = {error["path"]: error["message"] for error in errors}
    for function, (pattern, reason) in expected.items():
        message = messages[f"test_data.py::{function}"]
        assert repr(pattern) in message
        assert repr(str(root.resolve() / "testdata" / pattern)) in message
        assert reason in message


@param(None, ["unique.json"], 1)
@param("repeated.json", [], 1)
@param("unique.json", ["unique.json"], 0)
def test_duplicate_labels_are_reported_without_running_ambiguous_cases(
    target: str | None, labels: list[str], error_count: int
) -> None:
    """
    Report one error for an ambiguous label when selected, and run unique rows.
    """
    root = data.tempdir()
    fixture = Path(__file__).parent / "data" / "duplicate_rows.py.txt"
    shutil.copyfile(fixture, root / "test_data.py")
    write(root, "testdata/left/repeated.json", "1")
    write(root, "testdata/right/repeated.json", "2")
    write(root, "testdata/right/unique.json", "3")
    write(root, "testdata/third/repeated.json", "4")
    test_id = "test_data.py::test_parse"
    args = [] if target is None else [f"{test_id}[{target}]"]

    result = run_engtest(root, *args)

    assert result.returncode == (2 if error_count else 0), result.stderr + result.stdout
    assert executed_ids(root) == [f"{test_id}[{label}]" for label in labels]
    assert result.stderr.count("test_parse[repeated.json]: Duplicate parameter row label") == error_count


def _failure_traces(root: Path) -> dict[str, dict[str, Any]]:
    """
    Index saved failures by Test ID regardless of their dispatch order.
    """
    traces = {}
    for path in root.glob(".engtest/runs/*/f*.json"):
        trace = json.loads(path.read_text(encoding="utf-8"))
        assert trace["id"] not in traces
        traces[trace["id"]] = trace
    return traces


def test_invalid_contents_include_data_path_and_parser_error() -> None:
    """
    Preserve each invalid input's path and parser error in its own failure trace.
    """
    root = data.tempdir()
    inputs = {"json": '{"broken": }', "csv": "name,age\nAda", "toml": "name = "}
    fixture = Path(__file__).parent / "data" / "invalid_contents.py.txt"
    for method, contents in inputs.items():
        write(root / method, "testdata/invalid.payload", contents)
        shutil.copyfile(fixture, root / method / "test_data.py")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    traces = _failure_traces(root)
    assert len(traces) == len(inputs)
    for method in inputs:
        trace = traces[f"{method}/test_data.py::test_invalid"]
        resolved = str((root / method / "testdata/invalid.payload").resolve())
        assert "'invalid.payload'" in trace["traceback"]
        assert repr(resolved) in trace["traceback"]
        assert "invalid contents" in trace["traceback"]
        assert trace["data_files"] == [resolved]


def test_path_errors_include_the_requested_name_and_resolved_location() -> None:
    """
    Include the requested name and resolved location for each unusable data path.
    """
    root = data.tempdir()
    expected = {
        "missing-directory": ("testdata", "test data directory does not exist"),
        "wrong-directory": ("testdata", "expected a test data directory"),
        "directory-as-file": ("testdata/fixture.txt", "expected a regular file"),
        "shared-only": ("testdata/fixture.txt", "file does not exist"),
    }
    fixture = Path(__file__).parent / "data" / "load_path.py.txt"
    for layout in expected:
        local = root / layout / "tests/local"
        local.mkdir(parents=True)
        shutil.copyfile(fixture, local / "test_data.py")
    write(root, "wrong-directory/tests/local/testdata", "not a directory")
    (root / "directory-as-file/tests/local/testdata/fixture.txt").mkdir(parents=True)
    (root / "shared-only/tests/local/testdata").mkdir()
    write(root, "shared-only/tests/testdata/fixture.txt", "shared")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    traces = _failure_traces(root)
    assert len(traces) == len(expected)
    for layout, (path, reason) in expected.items():
        traceback = traces[f"{layout}/tests/local/test_data.py::test_load"]["traceback"]
        assert reason in traceback
        assert "'fixture.txt'" in traceback
        assert repr(str((root / layout / "tests/local" / path).resolve())) in traceback


def test_glob_requires_the_local_data_directory() -> None:
    """
    Report a missing local Test Data directory even when shared data exists.
    """
    root = data.tempdir()
    write(
        root,
        "tests/unit/test_data.py",
        """from engtest import data, param

@param(data.files("*.json"))
def test_parse(path):
    raise AssertionError("unexpected file")
""",
    )
    write(root, "tests/testdata/input.json", "{}")

    result = run_engtest(root)

    assert result.returncode == 2, result.stderr + result.stdout
    assert executed_ids(root) == []
    message = read_run(root)["discovery_errors"][0]["message"]
    assert "'*.json'" in message
    assert repr(str(root.resolve() / "tests/unit/testdata")) in message
    assert "test data directory does not exist" in message


def test_invalid_encoding_reports_the_data_path() -> None:
    """
    Attribute an invalid codec error to the Test Data file being read.
    """
    root = data.tempdir()
    write(
        root,
        "test_data.py",
        """from engtest import data

def test_load():
    data.text("fixture.txt", encoding="unknown-codec")
""",
    )
    write(root, "testdata/fixture.txt", "fixture")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    trace_path = next(root.glob(".engtest/runs/*/f*.json"))
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    assert "TestDataError" in trace["traceback"]
    assert repr(str(root.resolve() / "testdata/fixture.txt")) in trace["traceback"]
    assert "unknown encoding: unknown-codec" in trace["traceback"]


def test_relative_paths_cannot_escape_the_data_directory() -> None:
    """
    Reject parent traversal even when the resulting Test Data path exists.
    """
    root = data.tempdir()
    write(
        root,
        "test_data.py",
        """from engtest import data

def test_load():
    data.json("../outside.json")
""",
    )
    write(root, "outside.json", "{}")
    (root / "testdata").mkdir()

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    assert "'../outside.json'" in result.stdout
    assert repr(str(root.resolve() / "outside.json")) in result.stdout
    assert "use a relative path within the test data directory" in result.stdout
