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
from unittest.mock import patch

from engtest import data, param
from integration.cli_support import CliResult, invoke_cli, read_run, run_engtest

DATA = pathlib.Path(__file__).parent / "data" / "selection"
MAPPED_ROW = "test_rows.py::test_value[0]"
UNRELATED_ROW = "test_rows.py::test_value[1]"
UNRELATED_TEST = "test_other.py::test_unrelated"
NEW_TEST = "test_new.py::test_new"
INITIAL_TESTS = {MAPPED_ROW, UNRELATED_ROW, UNRELATED_TEST}
BASELINE = pathlib.Path(".engtest/selection-baseline.json")


def _profile(root: pathlib.Path, *args: str) -> tuple[CliResult, set[str]]:
    """
    Record modules loaded by the installed command in a fresh interpreter.
    """
    result = run_engtest(root, *args, env={**os.environ, "PYTHONPROFILEIMPORTTIME": "1"})
    modules = {line.split("|")[-1].strip() for line in result.stderr.splitlines() if line.startswith("import time:")}
    return result, modules


@param((), "suite", "auto", None)
@param(("--all", "--workers", "1", "--seed", "0"), "full", 1, 0)
@param(("--seed", "42", "-n", "auto"), "suite", "auto", 42)
@param(("--seed", "17", "-n", "0", "--all"), "full", 0, 17)
def test_common_runs_start_lightly(args: tuple[str, ...], mode: str, workers: str | int, seed: int | None) -> None:
    """
    Common successful runs respect selection and overrides without loading the command parser.
    """
    root = _named_suite_project()

    result, modules = _profile(root, *args)

    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS:" in result.stdout
    run = read_run(root)
    assert run["selection"]["mode"] == mode
    assert run["workers"] == workers
    if seed is not None:
        assert run["seed"] == seed
    assert "coverage" in modules
    assert "cyclopts" not in modules
    assert "rich" not in modules


@param(False, 3)
@param(True, 2)
def test_unchanged_run_skips_coverage_import_and_decoding(defaults: bool, count: int) -> None:
    """
    An unchanged rerun reuses evidence without loading coverage or terminal tooling.
    """
    root = _named_suite_project() if defaults else _git_project()
    hooks = data.tempdir()
    _copy(hooks, "no_snapshot_decode.py.txt", "sitecustomize.py")

    with patch.dict(os.environ, {"PYTHONPATH": str(hooks)}):
        initial, _ = _profile(root)
        repeated, modules = _profile(root)

    assert initial.returncode == 0, initial.stderr + initial.stdout
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert f"No affected Test Cases ({count} skipped)" in repeated.stdout
    assert "engtest.cli" in modules
    assert modules.isdisjoint({"coverage", "cyclopts", "rich"})


def test_unwritable_cache_preserves_normal_selection() -> None:
    """
    Full evidence still permits skipping Discovery when the optional cache is unavailable.
    """
    root = _git_project()
    (root / ".engtest" / "coverage-snapshot.selection").mkdir(parents=True)

    initial, _ = _run(root)
    repeated, manifest = _run(root)

    assert initial.returncode == 0, initial.stderr + initial.stdout
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert manifest["selection"]["skipped"] == 3
    assert manifest["discovery_output"]["stdout"] == ""


def test_active_coverage_prevents_reuse() -> None:
    """
    An outer coverage session starting on the second run prevents skipping unchanged tests.
    """
    root = _git_project()
    hooks = data.tempdir()
    _copy(hooks, "sitecustomize.py.txt", "sitecustomize.py")
    env = {**os.environ, "PYTHONPATH": str(hooks)}
    initial = run_engtest(root, env=env)
    assert initial.returncode == 0, initial.stderr + initial.stdout
    assert (root / BASELINE).is_file()

    repeated = run_engtest(root, env=env)

    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert "PASS: 3 tests passed" in repeated.stdout
    assert "another tracer is active" in repeated.stderr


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
    assert skipped["discovery_output"]["stdout"] == ""
    assert skipped["coverage"]["workers"] == 0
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


def test_default_suite_reuses_its_own_evidence() -> None:
    """
    Run the defaults once per environment, even without a full project baseline.
    """
    root = _named_suite_project()
    initial, unit = _run(root)

    repeated, skipped = _run(root)
    with patch.dict(os.environ, {"ENGTEST_FIXTURE_SETTING": "changed"}):
        changed, refreshed = _run(root)
        stable, unchanged = _run(root)

    assert initial.returncode == 0, initial.stderr + initial.stdout
    assert _ids(unit) == {f"tests/{MAPPED_ROW}", f"tests/{UNRELATED_ROW}"}
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert skipped["selection"]["skipped"] == 2 and not _ids(skipped)
    assert "collecting rows" in unit["discovery_output"]["stdout"]
    assert skipped["discovery_output"]["stdout"] == ""
    assert changed.returncode == 0, changed.stderr + changed.stdout
    assert "execution environment changed" in refreshed["selection"]["reason"]
    assert _ids(refreshed) == _ids(unit)
    assert stable.returncode == 0, stable.stderr + stable.stdout
    assert unchanged["selection"]["skipped"] == 2 and not _ids(unchanged)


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
    saved = invoke_cli(root, "coverage")
    refreshed = invoke_cli(root, "coverage", "subject.py", "--test", f"tests/{MAPPED_ROW}")
    retained = invoke_cli(root, "coverage", "--test", f"tests/{UNRELATED_ROW}")

    assert _ids(manifest) == {
        f"tests/{MAPPED_ROW}",
        f"tests/{UNRELATED_ROW}",
        f"integration/{UNRELATED_TEST}",
        NEW_TEST,
    }
    assert unchanged.returncode == 0, unchanged.stderr + unchanged.stdout
    assert skipped["selection"]["mode"] == "selected" and skipped["selection"]["skipped"] == 2
    assert _ids(skipped) == set()
    assert edited.returncode == 0, edited.stderr + edited.stdout
    assert "Project coverage minimums skipped" in unchanged.stdout
    assert "Project coverage minimums skipped" in edited.stdout
    assert _ids(selected) == {f"tests/{MAPPED_ROW}"}
    assert baseline_after_unchanged == (root / BASELINE).read_bytes() == baseline
    assert after_unchanged == coverage_path.read_bytes() == coverage
    assert saved.returncode == 0, saved.stderr + saved.stdout
    assert "unit" in saved.stdout.splitlines()[0]
    assert "integration/test_other.py" not in saved.stdout
    assert "subject.py  100.0%" in saved.stdout
    assert "hit         return VALUE + 1" in refreshed.stdout
    assert "tests/test_rows.py  " in retained.stdout


def test_coverage_follows_the_latest_suite_or_project() -> None:
    """
    Return to unit coverage after skipping every case and to project coverage after --all.
    """
    root = _named_suite_project()
    initial, _ = _run(root)
    unit = invoke_cli(root, "coverage")

    explicit, _ = _run(root, "--suite", "integration")
    integration = invoke_cli(root, "coverage")
    repeated, skipped = _run(root)
    restored = invoke_cli(root, "coverage")
    full, _ = _run(root, "--all")
    project = invoke_cli(root, "coverage")

    assert initial.returncode == 0, initial.stderr + initial.stdout
    assert "unit" in unit.stdout.splitlines()[0] and "subject.py  100.0%" in unit.stdout
    assert explicit.returncode == 0, explicit.stderr + explicit.stdout
    assert "integration/test_other.py  100.0%" in integration.stdout
    assert "tests/test_rows.py" not in integration.stdout
    assert repeated.returncode == 0, repeated.stderr + repeated.stdout
    assert skipped["selection"]["skipped"] == 2
    assert restored.stdout == unit.stdout
    assert full.returncode == 0, full.stderr + full.stdout
    assert "integration/test_other.py" in project.stdout and "tests/test_rows.py" in project.stdout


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


def test_explicit_suite_and_target_override_defaults() -> None:
    """
    Fall back to all default cases and support explicit suite and row selection.
    """
    root = _named_suite_project()
    row = f"tests/{UNRELATED_ROW}"

    fallback, unit = _run(root)
    explicit, integration = _run(root, "--suite=-integration")
    targeted, target = _run(root, row)
    unknown = invoke_cli(root, "--suite", "unknown")
    contradictory = invoke_cli(root, "--suite", "unit", "--all")
    contradictory_target = invoke_cli(root, "--suite", "integration", row)

    assert fallback.returncode == 0, fallback.stderr + fallback.stdout
    assert unit["suites"] == ["unit"] and _ids(unit) == {row, f"tests/{MAPPED_ROW}"}
    assert not (root / BASELINE).exists()
    assert explicit.returncode == 0, explicit.stderr + explicit.stdout
    assert "Project coverage minimums skipped" in explicit.stdout
    assert integration["suites"] == ["-integration"] and _ids(integration) == {f"integration/{UNRELATED_TEST}"}
    assert integration["coverage"]["status"] == "partial"
    assert integration["replay_args"][-1] == "--suite=-integration"
    assert targeted.returncode == 2, targeted.stderr + targeted.stdout
    assert _ids(target) == {row} and target["suites"] == []
    assert unknown.returncode == 2, unknown.stderr + unknown.stdout
    assert "unknown suite 'unknown'" in unknown.stderr
    assert contradictory.returncode == 2, contradictory.stderr + contradictory.stdout
    assert contradictory_target.returncode == 2, contradictory_target.stderr + contradictory_target.stdout


def _named_suite_project() -> pathlib.Path:
    """
    Configure the fixture with default unit tests, integration tests and an unassigned test.
    """
    root = _project_files()
    for directory, file in (("tests", "test_rows.py"), ("integration", "test_other.py")):
        (root / directory).mkdir()
        (root / file).rename(root / directory / file)
    _copy(root, "test_new.py.txt", "test_new.py")
    _copy(root, "named-suites.toml", "pyproject.toml")
    _commit_project(root)
    return root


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
    root = _project_files()
    _commit_project(root)
    return root


def _project_files() -> pathlib.Path:
    """
    Prepare the common selection inputs before choosing the suite layout.
    """
    root = data.tempdir()
    _copy(root, "gitignore.txt", ".gitignore")
    for path in ("subject.py", "test_rows.py", "test_other.py"):
        _copy(root, path + ".txt", path)
    return root


def _commit_project(root: pathlib.Path) -> None:
    """
    Commit the final fixture layout once.
    """
    _git(root, "init", "--quiet")
    _git(root, "add", "--all")
    _git(root, "commit", "--quiet", "-m", "Initial test project")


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
