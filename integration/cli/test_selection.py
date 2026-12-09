"""
Select affected Test Cases through the installed command.
"""

import contextlib
import json
import os
import pathlib
import shutil
import subprocess
from collections.abc import Generator
from typing import Any

from engtest import param
from integration.cli_support import CliResult, run_engtest, temporary_project

DATA = pathlib.Path(__file__).parent / "data" / "selection"
MAPPED_ROW = "test_rows.py::test_value[0]"
UNRELATED_ROW = "test_rows.py::test_value[1]"
UNRELATED_TEST = "test_other.py::test_unrelated"
NEW_TEST = "test_new.py::test_new"
INITIAL_TESTS = {MAPPED_ROW, UNRELATED_ROW, UNRELATED_TEST}
BASELINE = pathlib.Path(".engtest/selection-baseline.json")


@param("0")
@param("2")
def test_changed_source_runs_the_mapped_row_and_a_new_case(workers: str) -> None:
    """
    A body-only edit selects its observed row plus the previously unseen case.
    """
    with _git_project() as root:
        first, full = _run(root, workers=workers)
        assert first.returncode == 0, first.stderr + first.stdout
        assert _ids(full) == INITIAL_TESTS
        assert full["selection"]["mode"] == "full"
        baseline = (root / BASELINE).read_bytes()
        _copy(root, "changed_subject.py.txt", "subject.py")
        _copy(root, "test_new.py.txt", "test_new.py")

        result, selected = _run(root, workers=workers)

        assert result.returncode == 0, result.stderr + result.stdout
        assert _ids(selected) == {MAPPED_ROW, NEW_TEST}
        assert selected["selection"]["mode"] == "selected"
        included = selected["selection"]["included"]
        assert "subject.py" in included[MAPPED_ROW]
        assert "test_new.py" in included[NEW_TEST]
        assert selected["coverage"]["status"] == "partial"
        assert (root / BASELINE).read_bytes() == baseline


def test_explicit_target_and_all_bypass_affected_selection() -> None:
    """
    A Target still runs an unaffected row, and --all refreshes a dirty baseline.
    """
    with _git_project() as root:
        first, _ = _run(root)
        assert first.returncode == 0, first.stderr + first.stdout
        old_baseline = (root / BASELINE).read_bytes()
        _copy(root, "changed_subject.py.txt", "subject.py")

        targeted, target_run = _run(root, UNRELATED_ROW)

        assert targeted.returncode == 0, targeted.stderr + targeted.stdout
        assert _ids(target_run) == {UNRELATED_ROW}
        assert (root / BASELINE).read_bytes() == old_baseline

        full, full_run = _run(root, "--all")

        assert full.returncode == 0, full.stderr + full.stdout
        assert _ids(full_run) == INITIAL_TESTS
        assert full_run["selection"]["mode"] == "full"
        assert full_run["coverage"]["status"] == "complete"

        unchanged, unchanged_run = _run(root)

        assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
        assert "no affected" in unchanged.stdout.lower()
        assert _ids(unchanged_run) == set()
        assert unchanged_run["selection"]["mode"] == "selected"


@contextlib.contextmanager
def _git_project() -> Generator[pathlib.Path]:
    with temporary_project() as root:
        _copy(root, "gitignore.txt", ".gitignore")
        for path in ("subject.py", "test_rows.py", "test_other.py"):
            _copy(root, path + ".txt", path)
        _git(root, "init", "--quiet")
        _git(root, "add", "--all")
        _git(root, "commit", "--quiet", "-m", "Initial test project")
        yield root


def _copy(root: pathlib.Path, fixture: str, path: str) -> None:
    shutil.copyfile(DATA / fixture, root / path)


def _git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=engtest",
            "-c",
            "user.email=engtest@example.test",
            "-c",
            "commit.gpgSign=false",
            "-c",
            "core.hooksPath=.git/disabled-hooks",
            *args,
        ],
        cwd=root,
        env={
            name: value
            for name, value in os.environ.items()
            if not name.startswith("GIT_")
        },
        check=True,
        capture_output=True,
        timeout=10,
    )


def _run(
    root: pathlib.Path, *args: str, workers: str = "0"
) -> tuple[CliResult, dict[str, Any]]:
    runs = root / ".engtest" / "runs"
    before = set(runs.glob("*/run.json"))
    result = run_engtest(root, "-n", workers, *args)
    manifests = set(runs.glob("*/run.json")) - before
    assert len(manifests) == 1, result.stderr + result.stdout
    return result, json.loads(manifests.pop().read_text(encoding="utf-8"))


def _ids(manifest: dict[str, Any]) -> set[str]:
    return {test["id"] for test in manifest["tests"]}
