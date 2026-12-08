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


@param("0")
@param("2")
def test_only_the_failed_rows_data_paths_appear_in_its_trace(workers: str) -> None:
    with temporary_project() as root:
        write(
            root,
            "tests/parser/test_parser.py",
            """from engtest import data, param

@param(data.files("inputs/*.txt"))
def test_parse(path):
    data.shared.path("format.txt")
    data.shared.text("format.txt")
    assert path.read_text(encoding="utf-8").strip() == "good"

@param(data.directories("cases/*"))
def test_case(case):
    assert case.text("expected.txt").strip() == "expected"

def test_other():
    data.bytes("other.txt")
    assert False
""",
        )
        write(root, "tests/parser/testdata/inputs/bad.txt", "bad")
        write(root, "tests/parser/testdata/inputs/good.txt", "good")
        write(root, "tests/parser/testdata/cases/basic/expected.txt", "actual")
        write(root, "tests/parser/testdata/other.txt", "other")
        write(root, "tests/testdata/format.txt", "plain text")
        write(root, "tests/parser/testdata/test_raw_input.py", "not valid Python!")

        result = run_engtest(root, "-n", workers, "--seed", "9")

        assert result.returncode == 1, result.stderr + result.stdout
        assert result.stderr == ""
        assert "data_files" not in result.stdout
        assert "3 failed" in result.stdout
        traces = {}
        for path in root.glob(".engtest/runs/*/f*.json"):
            trace = json.loads(path.read_text(encoding="utf-8"))
            traces[trace["id"]] = trace["data_files"]
        assert traces == {
            "tests/parser/test_parser.py::test_parse[bad.txt]": [
                str((root / "tests/parser/testdata/inputs/bad.txt").resolve()),
                str((root / "tests/testdata/format.txt").resolve()),
            ],
            "tests/parser/test_parser.py::test_case[basic]": [
                str(
                    (root / "tests/parser/testdata/cases/basic/expected.txt").resolve()
                ),
            ],
            "tests/parser/test_parser.py::test_other": [
                str((root / "tests/parser/testdata/other.txt").resolve()),
            ],
        }
        assert (root / "tests/parser/testdata/inputs/bad.txt").read_text() == "bad"


def test_data_resolves_from_the_test_file_when_launched_elsewhere() -> None:
    with temporary_project() as root:
        write(
            root,
            "project/tests/parser/test_parser.py",
            """from engtest import data, param
from helper import local_message

MODULE_DATA = data.text("message")

@param(data.files("inputs/*.txt"))
def test_parse(path):
    assert MODULE_DATA == local_message() == "local"
    assert data.shared.text("message") == "shared"
    assert path.is_absolute()
    assert path.read_text(encoding="utf-8") == path.stem
""",
        )
        write(
            root,
            "helper.py",
            "from engtest import data\n\ndef local_message():\n    return data.text('message')",
        )
        write(root, "project/tests/parser/testdata/message", "local")
        write(root, "project/tests/testdata/message", "shared")
        write(root, "project/tests/parser/testdata/inputs/βeta.txt", "βeta")
        write(root, "project/tests/parser/testdata/inputs/alpha.txt", "alpha")
        write(root, "testdata/message", "working directory")
        write(root, "pyproject.toml", "[tool.engtest]\nrandom_order = false")

        result = run_engtest(root, "-n", "2", "project/tests/parser")

        assert result.returncode == 0, result.stderr + result.stdout
        assert executed_ids(root) == [
            "project/tests/parser/test_parser.py::test_parse[alpha.txt]",
            "project/tests/parser/test_parser.py::test_parse[βeta.txt]",
        ]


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
        assert trace["data_files"] == [
            str((root / "testdata/invalid.payload").resolve())
        ]


@param("missing-directory", "test data directory does not exist")
@param("wrong-directory", "expected a test data directory")
@param("directory-as-file", "expected a regular file")
@param("shared-only", "file does not exist")
def test_path_errors_include_the_requested_name_and_resolved_location(
    layout: str, reason: str
) -> None:
    with temporary_project() as root:
        write(
            root,
            "tests/local/test_data.py",
            """from engtest import data

def test_load():
    data.path("fixture.txt")
""",
        )
        directory = root / "tests/local/testdata"
        location = directory
        if layout == "wrong-directory":
            write(root, "tests/local/testdata", "not a directory")
        elif layout == "directory-as-file":
            location = directory / "fixture.txt"
            location.mkdir(parents=True)
        elif layout == "shared-only":
            directory.mkdir(parents=True)
            write(root, "tests/testdata/fixture.txt", "shared")
            location = directory / "fixture.txt"

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        trace_path = next(root.glob(".engtest/runs/*/f*.json"))
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        assert reason in trace["traceback"]
        assert "'fixture.txt'" in trace["traceback"]
        assert repr(str(location.resolve())) in trace["traceback"]


def test_glob_requires_the_local_data_directory() -> None:
    with temporary_project() as root:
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
    with temporary_project() as root:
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
    with temporary_project() as root:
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
