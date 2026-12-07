"""
Create isolated projects and launch the installed command.
"""

import contextlib
import dataclasses
import io
import json
import pathlib
import shutil
import sys
import tempfile
from collections.abc import Generator
from typing import Any

import sh


@contextlib.contextmanager
def temporary_project(
    source: pathlib.Path | None = None,
) -> Generator[pathlib.Path, None, None]:
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        if source is not None:
            shutil.copytree(source, root, dirs_exist_ok=True)
        yield root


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
