"""
Select affected Test Cases through the CLI.
"""

import json
import os
import pathlib
import py_compile
import shutil
import subprocess
from typing import Any

from engtest import data, param
from integration.cli_support import CliResult, invoke_cli, run_engtest

DATA = pathlib.Path(__file__).parent / "data" / "selection"
MAPPED_ROW = "test_rows.py::test_value[0]"
UNRELATED_ROW = "test_rows.py::test_value[1]"
UNRELATED_TEST = "test_other.py::test_unrelated"
NEW_TEST = "test_new.py::test_new"
INITIAL_TESTS = {MAPPED_ROW, UNRELATED_ROW, UNRELATED_TEST}
BASELINE = pathlib.Path(".engtest/selection-baseline.json")


# --- Helpers ---


def _edited_git_project() -> tuple[pathlib.Path, bytes]:
    """
    Edit a mapped function and add an unseen case after a full parallel run.
    """
    root = _git_project()
    first, full = _run(root, workers="2")
    assert first.returncode == 0, first.stderr + first.stdout
    assert _ids(full) == INITIAL_TESTS
    assert "baseline" in full["selection"]["reason"] and full["selection"]["mode"] == "full"
    baseline = (root / BASELINE).read_bytes()
    _copy(root, "changed_subject.py.txt", "subject.py")
    _copy(root, "test_new.py.txt", "test_new.py")
    return root, baseline


def _project_evidence(root: pathlib.Path) -> tuple[bytes, bytes]:
    """
    Read the project baseline and coverage snapshot exactly as saved.
    """
    return (root / BASELINE).read_bytes(), (root / ".engtest/coverage-snapshot.json").read_bytes()


def _edited_suite_project() -> tuple[pathlib.Path, tuple[bytes, bytes]]:
    """
    Record an incremental suite run after an unchanged suite reused full evidence.
    """
    root = _named_suite_project()
    full, _ = _run(root, "--all")
    assert full.returncode == 0, full.stderr + full.stdout
    evidence = _project_evidence(root)
    unchanged, _ = _run(root)
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    _copy(root, "changed_subject.py.txt", "subject.py")
    edited, _ = _run(root)
    assert edited.returncode == 0, edited.stderr + edited.stdout
    return root, evidence


def _named_suite_project() -> pathlib.Path:
    """
    Configure the fixture with default unit tests, integration tests and an unassigned test.
    """
    root = _git_project()
    for directory, file in (("tests", "test_rows.py"), ("integration", "test_other.py")):
        (root / directory).mkdir()
        (root / file).rename(root / directory / file)
    _copy(root, "test_new.py.txt", "test_new.py")
    _copy(root, "named-suites.toml", "pyproject.toml")
    _git(root, "add", "--all")
    _git(root, "commit", "--quiet", "-m", "Configure named suites")
    return root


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


def _tracked_project() -> pathlib.Path:
    """
    Add two script cases with separate dependencies.
    """
    root = _git_project()
    _copy(root, "first.py.txt", "first.py")
    _copy(root, "second.py.txt", "second.py")
    _copy(root, "shared.py.txt", "shared.py")
    _copy(root, "test_tracked.py.txt", "test_tracked.py")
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


# --- Tests ---


@param("0")
@param("2")
def test_select_tracked_commands(workers: str) -> None:
    """
    Merge independent script observations and retain an unrelated case after an edit.
    """
    root = _tracked_project()
    first, second = "test_tracked.py::test_first", "test_tracked.py::test_second"
    initial, full = _run(root, "--all", workers=workers)
    assert initial.returncode == 0, initial.stderr + initial.stdout
    baseline = (root / BASELINE).read_bytes()

    unchanged, repeat = _run(root, workers=workers)
    _copy(root, "changed_subject.py.txt", "subject.py")
    result, selected = _run(root, workers=workers)
    snapshot = json.loads((root / ".engtest/coverage-snapshot.json").read_bytes())

    assert full["coverage"]["status"] == "complete"
    assert json.loads(baseline)["cases"][first] == ["first.py", "shared.py", "subject.py", "test_tracked.py"]
    assert json.loads(baseline)["cases"][second] == ["second.py", "test_tracked.py"]
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    assert _ids(repeat) == set()
    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(selected) == {first, MAPPED_ROW}
    assert (root / BASELINE).read_bytes() == baseline
    assert snapshot["files"]["second.py"][0]["contexts"] == {"case:" + second: [1]}
    assert snapshot["files"]["first.py"][0]["observed_branches"]["case:" + first] == [[5, 6]]
    assert not list(root.glob(".coverage*"))


@param("0")
@param("2")
def test_rerun_subprocess_case(workers: str) -> None:
    """
    Keep a command case out of the unchanged selection shortcut.
    """
    root = _git_project()
    _copy(root, "test_cli.py.txt", "test_cli.py")
    children = {"test_cli.py::test_version", "test_cli.py::test_launch"}
    direct = "test_cli.py::test_direct"
    initial, full = _run(root, workers=workers)

    result, selected = _run(root, workers=workers)
    _copy(root, "changed_subject.py.txt", "subject.py")
    rerun, changed = _run(root, workers=workers)

    assert initial.returncode == 0, initial.stderr + initial.stdout
    assert _ids(full) == INITIAL_TESTS | children | {direct}
    assert full["coverage"]["status"] == "partial"
    assert "subprocess" in full["coverage"]["reason"]
    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(selected) == children
    assert selected["selection"]["skipped"] == 4
    assert rerun.returncode == 0, rerun.stderr + rerun.stdout
    assert _ids(changed) == children | {direct, MAPPED_ROW}


def test_git_selection_includes_affected_and_new_cases() -> None:
    """
    Select the observed row and unseen case without replacing the full baseline.
    """
    root, baseline = _edited_git_project()

    result, selected = _run(root, workers="2")

    assert result.returncode == 0, result.stderr + result.stdout
    assert _ids(selected) == {MAPPED_ROW, NEW_TEST}
    assert selected["selection"]["mode"] == "selected"
    included = selected["selection"]["included"]
    assert "subject.py" in included[MAPPED_ROW]
    assert "test_new.py" in included[NEW_TEST]
    assert selected["coverage"]["status"] == "partial"
    assert (root / BASELINE).read_bytes() == baseline


def test_target_preserves_baseline_after_selection() -> None:
    """
    Run an unrelated row explicitly while retaining the full baseline.
    """
    root, baseline = _edited_git_project()
    result, _ = _run(root, workers="2")
    assert result.returncode == 0, result.stderr + result.stdout

    target, targeted = _run(root, UNRELATED_ROW)

    assert target.returncode == 0, target.stderr + target.stdout
    assert _ids(targeted) == {UNRELATED_ROW}
    assert targeted["selection"]["mode"] == "target"
    assert (root / BASELINE).read_bytes() == baseline


def test_full_refresh_after_selection_and_target() -> None:
    """
    Refresh the baseline after selective and targeted runs so unchanged tests can skip.
    """
    root, baseline = _edited_git_project()
    result, _ = _run(root, workers="2")
    assert result.returncode == 0, result.stderr + result.stdout
    target, _ = _run(root, UNRELATED_ROW)
    assert target.returncode == 0, target.stderr + target.stdout
    forced, refreshed = _run(root, "--all", workers="2")
    assert forced.returncode == 0, forced.stderr + forced.stdout
    assert _ids(refreshed) == INITIAL_TESTS | {NEW_TEST}
    assert refreshed["selection"]["mode"] == "full"
    assert refreshed["coverage"]["status"] == "complete"

    unchanged, skipped = _run(root, workers="2")

    assert (root / BASELINE).read_bytes() != baseline
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    assert "no affected" in unchanged.stdout.lower()
    assert skipped["selection"]["mode"] == "selected"
    assert skipped["discovery_output"]["stdout"] == ""
    assert skipped["coverage"]["workers"] == 0
    assert _ids(skipped) == set()


def test_damaged_baseline_forces_recovery() -> None:
    """
    Recover with a full run when the refreshed baseline becomes unreadable.
    """
    root, _ = _edited_git_project()
    full, _ = _run(root, "--all", workers="2")
    assert full.returncode == 0, full.stderr + full.stdout
    unchanged, _ = _run(root, workers="2")
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    (root / BASELINE).write_text("{")

    recovery, recovered = _run(root, workers="2")

    assert recovery.returncode == 0, recovery.stderr + recovery.stdout
    assert recovered["selection"]["mode"] == "full"
    assert "baseline" in recovered["selection"]["reason"]
    assert _ids(recovered) == INITIAL_TESTS | {NEW_TEST}


def test_coverage_minimum_forces_a_full_run() -> None:
    """
    Configured coverage minimums force a full run even with a fresh baseline.
    """
    root, _ = _edited_git_project()
    full, _ = _run(root, "--all", workers="2")
    assert full.returncode == 0, full.stderr + full.stdout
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


def test_default_suite_reuses_its_own_evidence() -> None:
    """
    Run the defaults once per environment, even without a full project baseline.
    """
    root = _named_suite_project()
    initial, unit = _run(root)

    repeated, skipped = _run(root)

    assert initial.returncode == 0, initial.stderr + initial.stdout
    assert _ids(unit) == {f"tests/{MAPPED_ROW}", f"tests/{UNRELATED_ROW}"}
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert skipped["selection"]["skipped"] == 2
    assert not _ids(skipped)
    assert "collecting rows" in unit["discovery_output"]["stdout"]
    assert skipped["discovery_output"]["stdout"] == ""


def test_default_suite_reuses_refreshed_evidence() -> None:
    """
    Run once after an environment change and skip on the next run.
    """
    root = _named_suite_project()
    initial, unit = _run(root)
    assert initial.returncode == 0, initial.stderr + initial.stdout
    repeated, skipped = _run(root)
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert skipped["selection"]["skipped"] == 2
    env = dict(os.environ, ENGTEST_FIXTURE_SETTING="changed")
    changed, refreshed = _run(root, env=env)

    stable, unchanged = _run(root, env=env)

    assert changed.returncode == 0, changed.stderr + changed.stdout
    assert "execution environment changed" in refreshed["selection"]["reason"]
    assert _ids(refreshed) == _ids(unit)
    assert stable.returncode == 0, stable.stderr + stable.stdout
    assert unchanged["selection"]["skipped"] == 2
    assert not _ids(unchanged)


def test_default_suite_preserves_full_project_evidence() -> None:
    """
    Report fresh unit hits and skipped rows while preserving full project evidence.
    """
    root = _named_suite_project()
    full, manifest = _run(root, "--all")
    assert full.returncode == 0, full.stderr + full.stdout
    baseline = (root / BASELINE).read_bytes()
    coverage_path = root / ".engtest" / "coverage-snapshot.json"
    coverage = coverage_path.read_bytes()
    unchanged, skipped = _run(root)
    after_unchanged = coverage_path.read_bytes()
    baseline_after_unchanged = (root / BASELINE).read_bytes()
    _copy(root, "changed_subject.py.txt", "subject.py")

    edited, selected = _run(root)

    assert _ids(manifest) == {
        f"tests/{MAPPED_ROW}",
        f"tests/{UNRELATED_ROW}",
        f"integration/{UNRELATED_TEST}",
        NEW_TEST,
    }
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    assert skipped["selection"]["mode"] == "selected"
    assert skipped["selection"]["skipped"] == 2
    assert _ids(skipped) == set()
    assert edited.returncode == 0, edited.stderr + edited.stdout
    assert "Project coverage minimums skipped" in unchanged.stdout
    assert "Project coverage minimums skipped" in edited.stdout
    assert _ids(selected) == {f"tests/{MAPPED_ROW}"}
    assert baseline_after_unchanged == (root / BASELINE).read_bytes() == baseline
    assert after_unchanged == coverage_path.read_bytes() == coverage


def test_default_suite_reports_edited_coverage() -> None:
    """
    Report only unit coverage after a full run and a subsequent edit.
    """
    root, evidence = _edited_suite_project()

    saved = invoke_cli(root, "coverage")

    assert _project_evidence(root) == evidence
    assert saved.returncode == 0, saved.stderr + saved.stdout
    assert "unit" in saved.stdout.splitlines()[0]
    assert "integration/test_other.py" not in saved.stdout
    assert "subject.py  100.0%" in saved.stdout


@param(MAPPED_ROW, ("subject.py",), "hit         return VALUE + 1")
@param(UNRELATED_ROW, (), "tests/test_rows.py  ")
def test_default_suite_combines_fresh_and_retained_hits(row: str, files: tuple[str, ...], expected: str) -> None:
    """
    Refresh the edited row while retaining saved coverage for the skipped row.
    """
    root, evidence = _edited_suite_project()

    report = invoke_cli(root, "coverage", *files, "--test", f"tests/{row}")

    assert _project_evidence(root) == evidence
    assert report.returncode == 0, report.stderr + report.stdout
    assert expected in report.stdout


def test_coverage_follows_the_latest_suite_or_project() -> None:
    """
    Return to unit coverage after skipping every case and to project coverage after --all.
    """
    root = _named_suite_project()
    initial, _ = _run(root)
    assert initial.returncode == 0, initial.stderr + initial.stdout
    unit = invoke_cli(root, "coverage")
    assert "unit" in unit.stdout.splitlines()[0]
    assert "subject.py  100.0%" in unit.stdout
    explicit, _ = _run(root, "--suite", "integration")
    assert explicit.returncode == 0, explicit.stderr + explicit.stdout
    integration = invoke_cli(root, "coverage")
    assert "integration/test_other.py  100.0%" in integration.stdout
    assert "tests/test_rows.py" not in integration.stdout
    repeated, skipped = _run(root)
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert skipped["selection"]["skipped"] == 2
    restored = invoke_cli(root, "coverage")
    assert restored.stdout == unit.stdout
    full, _ = _run(root, "--all")
    assert full.returncode == 0, full.stderr + full.stdout

    project = invoke_cli(root, "coverage")

    assert "integration/test_other.py" in project.stdout
    assert "tests/test_rows.py" in project.stdout


def test_explicit_suite_excludes_stale_data() -> None:
    """
    A changed Test Data file invalidates its case in the explicit suite report.
    """
    root = _named_suite_project()
    (root / "integration/testdata").mkdir()
    _copy(root, "test_input.py.txt", "integration/test_input.py")
    _copy(root, "subject.py.txt", "integration/testdata/input.txt")
    case = "integration/test_input.py::test_input"
    explicit, _ = _run(root, "--suite", "integration")
    before = invoke_cli(root, "coverage", "--test", case)
    _copy(root, "changed_subject.py.txt", "integration/testdata/input.txt")

    after = invoke_cli(root, "coverage", "--test", case)

    assert explicit.returncode == 0, explicit.stderr + explicit.stdout
    assert "integration/test_input.py  " in before.stdout
    assert "No matching saved Test ID" in after.stdout


def test_explicit_suite_overrides_defaults() -> None:
    """
    Fall back to default cases before selecting an explicit suite.
    """
    root = _named_suite_project()
    fallback, unit = _run(root)
    assert fallback.returncode == 0, fallback.stderr + fallback.stdout
    assert unit["suites"] == ["unit"]
    assert _ids(unit) == {f"tests/{UNRELATED_ROW}", f"tests/{MAPPED_ROW}"}

    explicit, integration = _run(root, "--suite=-integration")

    assert not (root / BASELINE).exists()
    assert explicit.returncode == 0, explicit.stderr + explicit.stdout
    assert "Project coverage minimums skipped" in explicit.stdout
    assert integration["suites"] == ["-integration"]
    assert _ids(integration) == {f"integration/{UNRELATED_TEST}"}
    assert integration["coverage"]["status"] == "partial"
    assert integration["replay_args"][-1] == "--suite=-integration"


def test_default_run_discovers_a_directory_created_by_an_earlier_case() -> None:
    """
    An empty directory creates a new Parameter Row without changing Git inputs.
    """
    root = _git_project()
    _copy(root, "test_glob.py.txt", "test_glob.py")
    (root / "testdata" / "original").mkdir(parents=True)
    first, initial = _run(root)

    second, repeated = _run(root)

    assert first.returncode == 0, first.stderr + first.stdout
    assert second.returncode == 0, second.stderr + second.stdout
    assert _ids(initial) == INITIAL_TESTS | {"test_glob.py::test_directory[original]"}
    assert _ids(repeated) == {"test_glob.py::test_directory[new]"}


# --- Failures ---


def test_row_target_overrides_defaults() -> None:
    """
    Select only the requested row without a suite filter.
    """
    root = _named_suite_project()
    row = f"tests/{UNRELATED_ROW}"

    targeted, target = _run(root, row)

    assert targeted.returncode == 2, targeted.stderr + targeted.stdout
    assert _ids(target) == {row}
    assert target["suites"] == []
    assert not (root / BASELINE).exists()


def test_unknown_suite() -> None:
    """
    Identify the unknown suite in the usage error.
    """
    root = _named_suite_project()

    unknown = invoke_cli(root, "--suite", "unknown")

    assert unknown.returncode == 2, unknown.stderr + unknown.stdout
    assert "unknown suite 'unknown'" in unknown.stderr
    assert not (root / BASELINE).exists()


@param("unit", "--all")
@param("integration", f"tests/{UNRELATED_ROW}")
def test_suite_rejects_conflicting_selection(suite: str, selection: str) -> None:
    """
    Reject combining an explicit suite with a full run or a row target.
    """
    root = _named_suite_project()

    result = invoke_cli(root, "--suite", suite, selection)

    assert result.returncode == 2, result.stderr + result.stdout
    assert not (root / BASELINE).exists()


@param("0", "--all", INITIAL_TESTS)
@param("2", "--all", INITIAL_TESTS)
@param("0", "test_rows.py", {MAPPED_ROW, UNRELATED_ROW})
def test_runs_use_current_source_despite_stale_bytecode(workers: str, scope: str, expected: set[str]) -> None:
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
    assert _ids(run) == expected
    assert (root / BASELINE).exists() == target


def test_unverified_commands_rerun() -> None:
    """
    An observed command cannot vouch for an unobserved launch in the same case.
    """
    root = _git_project()
    _copy(root, "unsafe.py.txt", "unsafe.py")
    _copy(root, "shared.py.txt", "shared.py")
    _copy(root, "test_unsafe.py.txt", "test_unsafe.py")
    initial, full = _run(root)
    assert initial.returncode == 0, initial.stderr + initial.stdout

    result, repeat = _run(root)

    assert result.returncode == 0, result.stderr + result.stdout
    assert full["coverage"]["status"] == "partial"
    assert _ids(repeat) == _ids(full) - INITIAL_TESTS
    assert set(json.loads((root / BASELINE).read_bytes())["cases"]) == INITIAL_TESTS


def test_missing_launch_observer() -> None:
    """
    Withhold script evidence when startup silently prevents launch observation.
    """
    root = _tracked_project()
    startup = data.tempdir()
    _copy(startup, "sitecustomize.py.txt", "sitecustomize.py")
    env = {**os.environ, "PYTHONPATH": str(startup)}

    result, full = _run(root, env=env)

    assert result.returncode == 0, result.stderr + result.stdout
    assert full["coverage"]["status"] == "partial"
    assert set(json.loads((root / BASELINE).read_bytes())["cases"]) == INITIAL_TESTS
