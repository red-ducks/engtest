"""
Create isolated projects and launch the installed command.
"""

import contextlib
import dataclasses
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
from collections.abc import Generator
from typing import Any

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
    if os.name == "posix":
        import sh

        with open(os.devnull, "rb") as stdin:
            command = sh.Command(str(executable))(
                *args,
                _cwd=str(root),
                _in=stdin,
                _ok_code=list(range(-signal.NSIG, 256)),
                _return_cmd=True,
                _timeout=10,
                _tty_out=False,
            )
        return CliResult(
            command.exit_code, command.stdout.decode(), command.stderr.decode()
        )

    result = subprocess.run(
        [str(executable), *args],
        cwd=root,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return CliResult(result.returncode, result.stdout, result.stderr)


def read_run(root: pathlib.Path) -> dict[str, Any]:
    manifests = list(root.glob(".engtest/runs/*/run.json"))
    assert len(manifests) == 1
    return json.loads(manifests[0].read_text(encoding="utf-8"))


def executed_ids(root: pathlib.Path) -> list[str]:
    return [test["id"] for test in read_run(root)["tests"]]
