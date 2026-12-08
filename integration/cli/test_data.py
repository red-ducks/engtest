"""
Exercise test data through the installed CLI.
"""

import json

from engtest import param
from integration.cli_support import executed_ids, run_engtest, temporary_project, write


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


def test_selects_exactly_one_parameter_row() -> None:
    """
    Select one explicit parameter row by its numeric label.
    """
    with temporary_project() as root:
        write(
            root,
            "test_parser.py",
            """from engtest import param

@param(1)
@param(2)
def test_explicit(value):
    assert value == 2
""",
        )
        target = "test_parser.py::test_explicit[1]"

        result = run_engtest(root, target)

        assert result.returncode == 0, result.stderr + result.stdout
        assert executed_ids(root) == [target]
