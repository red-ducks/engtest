"""
Create isolated projects and exercise the command line.
"""

import dataclasses
import io
import json
import pathlib
import shutil
import subprocess
import sys
from contextlib import chdir, redirect_stderr, redirect_stdout
from typing import Any
from unittest.mock import patch

from engtest import data
from engtest.cli import main

ADDITION_TEST = "def test_addition():\n    assert 1 + 2 == 3\n"
PASSING_TEST = "def test_success():\n    assert True\n"
FAILING_TEST = "def test_failure():\n    assert False, 'deliberate failure'\n"


def copy_python_project(name: str) -> pathlib.Path:
    """
    Copy Python fixtures into a writable project, removing the .txt suffix.
    """
    root = data.tempdir()
    template = pathlib.Path(__file__).parent / "cli" / "data" / name
    for source in template.rglob("*.py.txt"):
        target = root / source.relative_to(template).with_suffix("")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return root


def write(root: pathlib.Path, path: str, *sources: str) -> None:
    """
    Write fixture fragments as one UTF-8 project file, creating its directories.
    """
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("\n".join(sources), encoding="utf-8")


@dataclasses.dataclass(frozen=True)
class CliResult:
    returncode: int
    stdout: str
    stderr: str


def invoke_cli(root: pathlib.Path, *args: str) -> CliResult:
    """
    Call the entry point for commands that do not run tests or load project code.
    """
    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        chdir(root),
        patch.object(sys, "argv", ["engtest", *args]),
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        status = main()
    return CliResult(status, stdout.getvalue(), stderr.getvalue())


def run_engtest(root: pathlib.Path, *args: str, env: dict[str, str] | None = None) -> CliResult:
    """
    Launch the installed CLI in the fixture project and capture its result.
    """
    executable = pathlib.Path(sys.executable).with_name("engtest")
    result = subprocess.run(
        [str(executable), *args],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return CliResult(result.returncode, result.stdout, result.stderr)


def read_run(root: pathlib.Path) -> dict[str, Any]:
    """
    Read the only run manifest written in a fresh fixture project.
    """
    manifests = list(root.glob(".engtest/runs/*/run.json"))
    assert len(manifests) == 1
    return json.loads(manifests[0].read_text(encoding="utf-8"))


def executed_ids(root: pathlib.Path) -> list[str]:
    """
    Return the Test IDs in the order recorded by the run manifest.
    """
    return [test["id"] for test in read_run(root)["tests"]]
