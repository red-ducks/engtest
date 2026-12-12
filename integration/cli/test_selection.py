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


@param("0")
@param("2")
def test_changed_source_runs_the_mapped_row_and_a_new_case(workers: str) -> None:
    """
    A body-only edit selects its observed row plus the previously unseen case.
    """
    root = _git_project()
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
    root = _git_project()
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout
    old_baseline = (root / BASELINE).read_bytes()
    _copy(root, "changed_subject.py.txt", "subject.py")

    targeted, target_run = _run(root, UNRELATED_ROW)
    targeted_baseline = (root / BASELINE).read_bytes()
    full, full_run = _run(root, "--all")
    unchanged, unchanged_run = _run(root)

    assert targeted.returncode == 0, targeted.stderr + targeted.stdout
    assert _ids(target_run) == {UNRELATED_ROW}
    assert targeted_baseline == old_baseline
    assert full.returncode == 0, full.stderr + full.stdout
    assert _ids(full_run) == INITIAL_TESTS
    assert full_run["selection"]["mode"] == "full"
    assert full_run["coverage"]["status"] == "complete"
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    assert "no affected" in unchanged.stdout.lower()
    assert _ids(unchanged_run) == set()
    assert unchanged_run["selection"]["mode"] == "selected"


def test_times_reuses_full_report_after_an_unchanged_run() -> None:
    """
    Show the measured run after a no-op and replace it after a Target runs.
    """
    root = _git_project()
    runs = root / ".engtest/runs"
    full, _ = _run(root, "--all")
    full_manifest = next(runs.glob("*/run.json")).relative_to(root)
    full_times = run_engtest(root, "times")
    source_intro = "Latest run skipped all Test Cases. Showing timings from"

    unchanged, unchanged_run = _run(root)
    unchanged_times = run_engtest(root, "times")
    before_target = set(runs.glob("*/run.json"))
    targeted, _ = _run(root, UNRELATED_ROW)
    targeted_times = run_engtest(root, "times")
    (target_manifest,) = set(runs.glob("*/run.json")) - before_target
    first_repeat, _ = _run(root)
    second_repeat, _ = _run(root)
    repeated_times = run_engtest(root, "times")

    assert full.returncode == 0, full.stderr + full.stdout
    assert full_times.returncode == 0, full_times.stderr + full_times.stdout
    assert {line.split()[-1] for line in full_times.stdout.splitlines()} == INITIAL_TESTS
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    assert "no affected" in unchanged.stdout.lower()
    assert _ids(unchanged_run) == set()
    assert unchanged_times.returncode == 0, unchanged_times.stderr + unchanged_times.stdout
    assert unchanged_times.stdout == f"{source_intro} {full_manifest.as_posix()}.\n{full_times.stdout}"
    assert targeted.returncode == 0, targeted.stderr + targeted.stdout
    assert targeted_times.returncode == 0, targeted_times.stderr + targeted_times.stdout
    assert [line.split()[-1] for line in targeted_times.stdout.splitlines()] == [UNRELATED_ROW]
    assert first_repeat.returncode == 0, first_repeat.stderr + first_repeat.stdout
    assert second_repeat.returncode == 0, second_repeat.stderr + second_repeat.stdout
    assert repeated_times.returncode == 0, repeated_times.stderr + repeated_times.stdout
    assert (
        repeated_times.stdout
        == f"{source_intro} {target_manifest.relative_to(root).as_posix()}.\n{targeted_times.stdout}"
    )


def test_coverage_thresholds_run_all_cases_with_an_unchanged_baseline() -> None:
    """
    Configured minimums still measure full-suite coverage on a repeat run.
    """
    root = _git_project()
    (root / "app").mkdir()
    _copy(root, "subject.py.txt", "app/subject.py")
    (root / "pyproject.toml").write_text(
        '[tool.engtest.coverage]\nsource = "app"\nmin_line = 0\n',
        encoding="utf-8",
    )
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout
    assert (root / BASELINE).is_file()

    result, run = _run(root)

    assert result.returncode == 0, result.stderr + result.stdout
    assert run["selection"]["mode"] == "full"
    assert run["coverage"]["status"] == "complete"
    assert _ids(run) == INITIAL_TESTS


def test_empty_discovery_retains_the_no_tests_exit() -> None:
    """
    A Git checkout with no collected Test Cases still returns exit code 5.
    """
    root = _git_project()
    (root / "test_rows.py").unlink()
    (root / "test_other.py").unlink()

    result, run = _run(root)

    assert result.returncode == 5, result.stderr + result.stdout
    assert "No tests found" in result.stdout
    assert _ids(run) == set()


def test_a_new_case_in_an_edited_test_file_keeps_selection_local() -> None:
    """
    An ordinary declaration runs with its file's cases and skips other files.
    """
    root = _git_project()
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout
    declaration = (DATA / "test_new.py.txt").read_text(encoding="utf-8")
    with (root / "test_other.py").open("a", encoding="utf-8") as file:
        file.write("\n\n" + declaration)

    result, run = _run(root)

    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(run) == {UNRELATED_TEST, "test_other.py::test_new"}
    assert run["selection"]["mode"] == "selected"


@param("missing")
@param("malformed")
def test_unusable_baseline_runs_the_full_suite(problem: str) -> None:
    """
    A missing or malformed baseline triggers a full run after a source edit.
    """
    root = _git_project()
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout
    _copy(root, "changed_subject.py.txt", "subject.py")
    _invalidate_baseline(root / BASELINE, problem)

    result, run = _run(root)

    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(run) == INITIAL_TESTS
    assert run["selection"]["mode"] == "full"
    assert "baseline" in result.stdout.lower()


def _invalidate_baseline(baseline: pathlib.Path, problem: str) -> None:
    """
    Remove the baseline or replace its contents with invalid JSON.
    """
    if problem == "missing":
        baseline.unlink()
        return
    baseline.write_text("{", encoding="utf-8")


def test_an_incomplete_full_run_leaves_no_trustworthy_baseline() -> None:
    """
    A successful full run with lost coverage cannot supply selection history.
    """
    root = _git_project()
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout
    _copy(root, "test_trace.py.txt", "test_trace.py")

    refresh, incomplete = _run(root, "--all")
    (root / "test_trace.py").unlink()
    select, next_run = _run(root)

    assert refresh.returncode == 0, refresh.stderr + refresh.stdout
    assert incomplete["coverage"]["status"] in {"partial", "uncollected"}
    assert select.returncode == 0, select.stderr + select.stdout
    assert _ids(next_run) == INITIAL_TESTS
    assert next_run["selection"]["mode"] == "full"


def test_a_changed_execution_environment_makes_the_baseline_stale() -> None:
    """
    Switching worker settings reruns all cases even in the same checkout.
    """
    root = _git_project()
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout

    result, run = _run(root, workers="2")

    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(run) == INITIAL_TESTS
    assert run["selection"]["mode"] == "full"
    assert "execution environment changed" in result.stdout.lower()


@param("CODEX_TOOL_CALL_ID", set(), "selected", "no affected")
@param("CODEX_TOOL_CALL_ID_SETTING", INITIAL_TESTS, "full", "execution environment changed")
def test_environment_variable_changes_control_baseline_reuse(
    variable: str, expected_ids: set[str], expected_mode: str, expected_message: str
) -> None:
    """
    Exempt only the Codex tool-call ID when deciding whether to reuse a baseline.
    """
    root = _git_project()
    env = {**os.environ, variable: "first"}
    first, _ = _run(root, env=env)
    assert first.returncode == 0, first.stderr + first.stdout

    result, run = _run(root, env={**env, variable: "second"})

    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(run) == expected_ids
    assert run["selection"]["mode"] == expected_mode
    assert expected_message in result.stdout.lower()


@param("changed_constant.py.txt", "subject.py")
@param("pyproject.toml.txt", "pyproject.toml")
def test_discovery_or_configuration_changes_widen_selection(fixture: str, path: str) -> None:
    """
    Import-time Python changes and Runner configuration can affect the whole suite.
    """
    root = _git_project()
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout
    _copy(root, fixture, path)

    result, run = _run(root)

    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(run) == INITIAL_TESTS
    assert run["selection"]["mode"] == "full"


def test_a_new_test_file_cannot_hide_discovery_side_effects() -> None:
    """
    Widen when a new Test File mutates a module used by an existing case.
    """
    root = _git_project()
    first, _ = _run(root)
    assert first.returncode == 0, first.stderr + first.stdout
    _copy(root, "test_discovery_effect.py.txt", "test_discovery_effect.py")

    result, run = _run(root)

    assert result.returncode == 1, result.stdout
    assert _ids(run) == INITIAL_TESTS | {"test_discovery_effect.py::test_new"}
    assert run["selection"]["mode"] == "full"


@param("0")
@param("2")
def test_a_full_run_uses_current_source_despite_stale_bytecode(workers: str) -> None:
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

    result, run = _run(root, "--all", workers=workers)

    assert result.returncode == 1, result.stdout
    assert _ids(run) == INITIAL_TESTS
    assert not (root / BASELINE).exists()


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


def _run(
    root: pathlib.Path, *args: str, workers: str = "0", env: dict[str, str] | None = None
) -> tuple[CliResult, dict[str, Any]]:
    """
    Return the CLI result and the single new run manifest it published.
    """
    runs = root / ".engtest" / "runs"
    before = set(runs.glob("*/run.json"))
    result = run_engtest(root, "-n", workers, *args, env=env)
    manifests = set(runs.glob("*/run.json")) - before
    assert len(manifests) == 1, result.stderr + result.stdout
    return result, json.loads(manifests.pop().read_text(encoding="utf-8"))


def _ids(manifest: dict[str, Any]) -> set[str]:
    """
    Collect executed Test IDs without depending on dispatch order.
    """
    return {test["id"] for test in manifest["tests"]}
