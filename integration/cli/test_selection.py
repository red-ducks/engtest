"""
Select affected Test Cases through the installed command.
"""

import json
import os
import pathlib
import py_compile
import shutil
import subprocess
from typing import Any

from engtest import data, param
from integration.cli_support import CliResult, run_engtest

DATA = pathlib.Path(__file__).parent / "data" / "selection"
MAPPED_ROW = "test_rows.py::test_value[0]"
UNRELATED_ROW = "test_rows.py::test_value[1]"
UNRELATED_TEST = "test_other.py::test_unrelated"
NEW_TEST = "test_new.py::test_new"
INITIAL_TESTS = {MAPPED_ROW, UNRELATED_ROW, UNRELATED_TEST}
BASELINE = pathlib.Path(".engtest/selection-baseline.json")


def test_git_selection_and_explicit_overrides() -> None:
    """
    A body-only edit selects its observed row plus the previously unseen case.
    """
    root = _git_project()
    first, full = _run(root, workers="2")
    assert first.returncode == 0, first.stderr + first.stdout
    assert _ids(full) == INITIAL_TESTS
    assert "baseline" in full["selection"]["reason"] and full["selection"]["mode"] == "full"
    baseline = (root / BASELINE).read_bytes()
    _copy(root, "changed_subject.py.txt", "subject.py")
    _copy(root, "test_new.py.txt", "test_new.py")

    result, selected = _run(root, workers="2")
    preserved = (root / BASELINE).read_bytes()
    target, targeted = _run(root, UNRELATED_ROW)
    after_target = (root / BASELINE).read_bytes()
    forced, refreshed = _run(root, "--all", workers="2")
    unchanged, skipped = _run(root, workers="2")
    refreshed_baseline = (root / BASELINE).read_bytes()
    (root / BASELINE).write_text("{")
    recovery, recovered = _run(root, workers="2")
    _check_coverage_minimum(root)

    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(selected) == {MAPPED_ROW, NEW_TEST}
    assert selected["selection"]["mode"] == "selected"
    included = selected["selection"]["included"]
    assert "subject.py" in included[MAPPED_ROW]
    assert "test_new.py" in included[NEW_TEST]
    assert selected["coverage"]["status"] == "partial"
    assert preserved == after_target == baseline
    assert target.returncode == 0, target.stderr + target.stdout
    assert _ids(targeted) == {UNRELATED_ROW}
    assert targeted["selection"]["mode"] == "target"
    assert forced.returncode == 0, forced.stderr + forced.stdout
    assert _ids(refreshed) == INITIAL_TESTS | {NEW_TEST}
    assert refreshed["selection"]["mode"] == "full"
    assert refreshed["coverage"]["status"] == "complete"
    assert refreshed_baseline != baseline
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    assert "no affected" in unchanged.stdout.lower()
    assert skipped["selection"]["mode"] == "selected"
    assert _ids(skipped) == set()
    assert recovery.returncode == 0, recovery.stderr + recovery.stdout
    assert recovered["selection"]["mode"] == "full"
    assert "baseline" in recovered["selection"]["reason"]
    assert _ids(recovered) == INITIAL_TESTS | {NEW_TEST}


def _check_coverage_minimum(root: pathlib.Path) -> None:
    """
    Configured coverage minimums force a full run even with a fresh baseline.
    """
    (root / "app").mkdir()
    _copy(root, "subject.py.txt", "app/subject.py")
    _copy(root, "minimum.toml", "pyproject.toml")
    configured, _ = _run(root)
    assert (root / BASELINE).is_file()
    repeat, measured = _run(root)

    assert configured.returncode == 0, configured.stderr + configured.stdout
    assert repeat.returncode == 0, repeat.stderr + repeat.stdout
    assert measured["selection"]["mode"] == "full"
    assert measured["coverage"]["status"] == "complete"
    assert _ids(measured) == INITIAL_TESTS | {NEW_TEST}


@param("0", "--all")
@param("2", "--all")
@param("0", "test_rows.py")
def test_runs_use_current_source_despite_stale_bytecode(workers: str, scope: str) -> None:
    """
    A same-size source edit must reach the tests before a baseline is published.
    """
    root = _git_project()
    subject = root / "subject.py"
    timestamps = subject.stat()
    py_compile.compile(str(subject), doraise=True)
    first, _ = _run(root, workers=workers)
    assert first.returncode == 0, first.stderr + first.stdout
    _copy(root, "same_size_subject.py.txt", "subject.py")
    os.utime(subject, ns=(timestamps.st_atime_ns, timestamps.st_mtime_ns))

    target = scope == "test_rows.py"
    result, run = _run(root, scope, workers=workers)

    assert result.returncode == 1, result.stdout
    assert _ids(run) == (INITIAL_TESTS - {UNRELATED_TEST} if target else INITIAL_TESTS)
    assert (root / BASELINE).exists() == target


def _git_project() -> pathlib.Path:
    """
    Commit the fixture project used to establish a full-run baseline.
    """
    root = data.tempdir()
    _copy(root, "gitignore.txt", ".gitignore")
    for path in ("subject.py", "test_rows.py", "test_other.py"):
        _copy(root, path + ".txt", path)
    _git(root, "init", "--quiet")
    _git(root, "add", "--all")
    _git(root, "commit", "--quiet", "-m", "Initial test project")
    return root


def _copy(root: pathlib.Path, fixture: str, path: str) -> None:
    """
    Copy one selection fixture to its runtime project path.
    """
    shutil.copyfile(DATA / fixture, root / path)


def _git(root: pathlib.Path, *args: str) -> None:
    """
    Run Git in the fixture project with controlled identity and environment.
    """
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
        env={name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
        check=True,
        capture_output=True,
        timeout=10,
    )


def _run(root: pathlib.Path, *args: str, workers: str = "0") -> tuple[CliResult, dict[str, Any]]:
    """
    Return the CLI result and the single new run manifest it published.
    """
    runs = root / ".engtest" / "runs"
    before = set(runs.glob("*/run.json"))
    result = run_engtest(root, "-n", workers, *args)
    manifests = set(runs.glob("*/run.json")) - before
    assert len(manifests) == 1, result.stderr + result.stdout
    return result, json.loads(manifests.pop().read_text(encoding="utf-8"))


def _ids(manifest: dict[str, Any]) -> set[str]:
    """
    Collect executed Test IDs without depending on dispatch order.
    """
    return {test["id"] for test in manifest["tests"]}
