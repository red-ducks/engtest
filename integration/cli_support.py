"""
Create isolated projects and launch the installed command.
"""

import contextlib
import dataclasses
import io
import json
import pathlib
import sys
import tempfile
from collections.abc import Generator
from typing import Any

import sh

ADDITION_TEST = "def test_addition():\n    assert 1 + 2 == 3\n"
PASSING_TEST = "def test_success():\n    assert True\n"
FAILING_TEST = "def test_failure():\n    assert False, 'deliberate failure'\n"


@contextlib.contextmanager
def temporary_project() -> Generator[pathlib.Path, None, None]:
    with tempfile.TemporaryDirectory() as directory:
        yield pathlib.Path(directory)


def write(root: pathlib.Path, path: str, *sources: str) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("\n".join(sources), encoding="utf-8")


@dataclasses.dataclass(frozen=True)
class CliResult:
    returncode: int
    stdout: str
    stderr: str


def run_engtest(root: pathlib.Path, *args: str) -> CliResult:
    executable = pathlib.Path(sys.executable).with_name("engtest")
    command = sh.Command(str(executable))
    try:
        result = command(
            *args, _cwd=str(root), _tty_out=False, _return_cmd=True, _timeout=10
        )
    except sh.ErrorReturnCode as failure:
        result = failure

    with (
        io.TextIOWrapper(io.BytesIO(result.stdout)) as stdout,
        io.TextIOWrapper(io.BytesIO(result.stderr)) as stderr,
    ):
        return CliResult(result.exit_code, stdout.read(), stderr.read())


def read_run(root: pathlib.Path) -> dict[str, Any]:
    manifests = list(root.glob(".engtest/runs/*/run.json"))
    assert len(manifests) == 1
    return json.loads(manifests[0].read_text(encoding="utf-8"))


def executed_ids(root: pathlib.Path) -> list[str]:
    return [test["id"] for test in read_run(root)["tests"]]
