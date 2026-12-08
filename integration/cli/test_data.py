"""
Exercise test data through the installed CLI.
"""

import json

from engtest import param
from integration.cli_support import (
    executed_ids,
    read_run,
    run_engtest,
    temporary_project,
    write,
)


@param("test_parse[sub/a[1].json]")
@param("test_case[second]")
@param("test_explicit[1]")
def test_selects_exactly_one_parameter_row(suffix: str) -> None:
    with temporary_project() as root:
        write(
            root,
            "test_parser.py",
            """from engtest import data, param

@param(data.files("valid/**"))
def test_parse(path):
    assert path.parent.name == "sub"

@param(data.directories("cases/*"))
def test_case(case):
    assert case.json("input.json") == 2

@param(1)
@param(2)
def test_explicit(value):
    assert value == 2
""",
        )
        write(root, "testdata/valid/a[1].json", "1")
        write(root, "testdata/valid/sub/a[1].json", "2")
        write(root, "testdata/cases/first/input.json", "1")
        write(root, "testdata/cases/second/input.json", "2")
        target = f"test_parser.py::{suffix}"

        result = run_engtest(root, target)

        assert result.returncode == 0, result.stderr + result.stdout
        assert executed_ids(root) == [target]


@param("files", "missing/*.json", "glob matched no file entries")
@param("directories", "fixture.txt", "glob matched no entries of type directory")
@param("files", "folder", "glob matched no entries of type file")
def test_invalid_data_glob_is_a_discovery_error(
    method: str, pattern: str, reason: str
) -> None:
    with temporary_project() as root:
        write(
            root,
            "test_data.py",
            f"""from engtest import data, param

@param(data.{method}({pattern!r}))
def test_invalid(value):
    raise AssertionError("invalid row executed")

def test_valid():
    pass
""",
        )
        write(root, "testdata/folder/entry.json", "42")
        write(root, "testdata/fixture.txt", "fixture")

        result = run_engtest(root)

        assert result.returncode == 2, result.stderr + result.stdout
        assert executed_ids(root) == ["test_data.py::test_valid"]
        message = read_run(root)["discovery_errors"][0]["message"]
        assert repr(pattern) in message
        location = root.resolve() / "testdata" / pattern
        assert repr(str(location)) in message
        assert reason in message


def test_duplicate_labels_are_reported_without_running_ambiguous_cases() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_data.py",
            """from engtest import data, param

@param(data.files("left/*.json"))
@param(data.files("right/*.json"))
def test_parse(path):
    assert path.name == "unique.json"
""",
        )
        write(root, "testdata/left/repeated.json", "1")
        write(root, "testdata/right/repeated.json", "2")
        write(root, "testdata/right/unique.json", "3")

        result = run_engtest(root)

        assert result.returncode == 2, result.stderr + result.stdout
        assert executed_ids(root) == ["test_data.py::test_parse[unique.json]"]
        assert (
            "test_parse[repeated.json]: Duplicate parameter row label" in result.stderr
        )


@param("json", '{"broken": }')
@param("csv", "name,age\nAda")
@param("toml", "name = ")
def test_invalid_contents_include_data_path_and_parser_error(
    method: str, contents: str
) -> None:
    with temporary_project() as root:
        write(
            root,
            "test_data.py",
            f"""from engtest import data

def test_invalid():
    data.{method}("invalid.payload")
""",
        )
        write(root, "testdata/invalid.payload", contents)

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        trace_path = next(root.glob(".engtest/runs/*/f*.json"))
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        assert "'invalid.payload'" in trace["traceback"]
        assert "invalid contents" in trace["traceback"]
        assert (
            repr(str((root / "testdata/invalid.payload").resolve()))
            in trace["traceback"]
        )
