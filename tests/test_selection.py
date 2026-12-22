"""
Exercise selection against a full baseline and changing coverage evidence.
"""

import hashlib
import io
import os
import shutil
import subprocess
from contextlib import chdir, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engtest import data, expect_error, param
from engtest.capture import CapturedOutput
from engtest.cli import app
from engtest.coverage_artifact import CoverageShard, FileCoverage, RunCoverage
from engtest.coverage_snapshot import Snapshot, load_snapshot, refresh_selection, unchanged_cases, update_snapshot
from engtest.diagnostics import write_diagnostics
from engtest.discovery import TestCase
from engtest.execution import RunResult, TestResult
from engtest.git_snapshot import FileState, GitSnapshot
from engtest.selection import Selection, select
from engtest.selection_baseline import (
    Baseline,
    ProjectState,
    build_baseline,
    environment_signature,
    load_baseline,
    save_baseline,
    testdata_signature,
    valid_baseline,
)
from engtest.times_report import report_saved_times

DATA = Path(__file__).parent / "data" / "selection"
ROW = "test_rows.py::test_value[0]"
SKIPPED = "test_rows.py::test_value[1]"
OTHER = "test_other.py::test_unrelated"
ALL = (ROW, SKIPPED, OTHER)
SNAPSHOT = ".engtest/coverage-snapshot.json"


# --- Helpers ---


def project() -> Path:
    """
    Prepare two rows, only one of which observes the subject and helper.
    """
    root = data.tempdir()
    for name in ("test_rows", "test_other", "coverage_helper"):
        shutil.copy(DATA / f"{name}.py.txt", root / f"{name}.py")
    shutil.copy(DATA / "coverage_subject.py.txt", root / "subject.py")
    return root


def files(root: Path) -> GitSnapshot:
    """
    Model an unstaged working tree without invoking Git.
    """
    return {
        path.name: FileState(digest=hashlib.sha256(path.read_bytes()).hexdigest(), index=None, executable=False)
        for path in root.iterdir()
        if path.is_file()
    }


def cases(root: Path, *ids: str) -> list[TestCase]:
    """
    Associate each Test ID with its declaring file.
    """
    return [TestCase(name, lambda: None, root / name.partition("::")[0]) for name in ids]


def _prepare_baseline(root: Path, problem: str) -> None:
    """
    Leave the baseline missing or replace a saved baseline with malformed JSON.
    """
    if problem == "malformed":
        full_run(root)
        (root / ".engtest/selection-baseline.json").write_text("{")


def _edit_subject(root: Path, keep_helper_edit: bool) -> None:
    """
    Change the subject and optionally its helper before the first rerun.
    """
    shutil.copy(DATA / "coverage_subject_b.py.txt", root / "subject.py")
    if keep_helper_edit:
        shutil.copy(DATA / "coverage_helper_changed.py.txt", root / "coverage_helper.py")


def _drop_helper_dependency(root: Path, keep_helper_edit: bool) -> None:
    """
    Rerun the affected row after each edit and verify the second removes its helper.
    """
    _edit_subject(root, keep_helper_edit)
    first = affected(root)
    rerun_row(root)
    shutil.copy(DATA / "coverage_subject_c.py.txt", root / "subject.py")
    second = affected(root)
    rerun_row(root, helper=False)
    dropped = load_snapshot(root)
    assert set(first.included) == set(second.included) == {ROW}
    assert dropped is not None
    assert "coverage_helper.py" not in dropped.files


def _create_glob_entry(inputs: Path, entry: str) -> None:
    """
    Create a glob match that Git does not track.
    """
    if entry == "empty_directory":
        (inputs / entry).mkdir()
    if entry == "ignored_file":
        (inputs / entry).touch()


def _unusable_snapshot(root: Path, state: str) -> Snapshot | None:
    """
    Simulate unavailable or incomplete coverage from a previous full run.
    """
    saved = load_snapshot(root, verify_source=False)
    assert saved is not None and saved.inputs is not None
    if state == "failed":
        saved.incomplete = True
    if state == "partial":
        saved.files.pop("test_other.py")
    if state == "missing":
        saved = None
    if state == "damaged":
        (root / SNAPSHOT).write_bytes(b"{")
        saved = load_snapshot(root, verify_source=False)
    return saved


def evidence(root: Path, ids: tuple[str, ...], *, helper: bool = True) -> RunCoverage:
    """
    Supply per-case dependencies for a full run or a rerun of the affected row.
    """
    hits: dict[str, dict[str, list[int]]] = {}
    for name in ids:
        path = name.partition("::")[0]
        hits.setdefault(path, {})["case:" + name] = [2]
    if ROW in ids:
        hits["subject.py"] = {"case:" + ROW: [2]}
        if helper:
            hits["coverage_helper.py"] = {"case:" + ROW: [2]}
    shard = CoverageShard(id="serial", files={})
    coverage = RunCoverage([str(root)], 0, [shard])
    for path, contexts in hits.items():
        digest = hashlib.sha256((root / path).read_bytes()).hexdigest()
        coverage.initial_digests[path] = digest
        shard["files"][path] = FileCoverage(
            sha256_at_export=digest,
            contexts=contexts,
            observed_arcs={owner: [(-1, 2)] for owner in contexts},
            possible_branches=[],
            observed_branches={owner: [] for owner in contexts},
        )
    if ROW in ids:
        record_subject(root, shard)
    return coverage


def record_subject(root: Path, shard: CoverageShard) -> None:
    """
    Capture distinct paths for the original conditional and the two edits.
    """
    subject = shard["files"]["subject.py"]
    owner = "case:" + ROW
    source = (root / "subject.py").read_bytes()
    if source == (DATA / "coverage_subject_c.py.txt").read_bytes():
        return
    changed = (root / "coverage_helper.py").read_bytes() == (DATA / "coverage_helper_changed.py.txt").read_bytes()
    if changed:
        shard["files"]["coverage_helper.py"]["contexts"][owner] = [2, 3]
    if source == (DATA / "coverage_subject_b.py.txt").read_bytes():
        subject["contexts"][owner] = [2, 4]
        return
    destination = 6 if changed else 5
    subject["contexts"][owner] = [2, 4, destination]
    subject["possible_branches"] = [(4, 5), (4, 6)]
    subject["observed_arcs"][owner].extend([(2, 4), (4, destination)])
    subject["observed_branches"][owner] = [(4, destination)]


def full_run(root: Path, environment: str = "same") -> Baseline:
    """
    Save a complete set of case dependencies and matching snapshot.
    """
    results = [TestResult(name, 1, None) for name in ALL]
    coverage = evidence(root, ALL)
    coverage.initial_testdata = testdata_signature(root, files(root))
    baseline = build_baseline(ProjectState(root, files(root), environment), cases(root, *ALL), results, coverage)
    assert baseline is not None
    save_baseline(root, baseline)
    run = RunResult(root, None, None, 0, results, [], CapturedOutput())
    update_snapshot(run, coverage, set(ALL), inputs=baseline)
    return baseline


def affected(root: Path) -> Selection:
    """
    Check the original baseline and then the latest coverage inputs.
    """
    project = ProjectState(root, files(root), "same")
    discovered = cases(root, *ALL)
    selected = select(project, load_baseline(root), discovered)
    previous = load_snapshot(root, verify_source=False)
    return refresh_selection(project, discovered, selected, previous)


def rerun_row(root: Path, *, helper: bool = True) -> None:
    """
    Replace one row's evidence without updating the full-run baseline.
    """
    previous = load_snapshot(root, verify_source=False)
    assert previous is not None and previous.inputs is not None
    results = [TestResult(ROW, 1, None)]
    coverage = evidence(root, (ROW,), helper=helper)
    inputs = build_baseline(
        ProjectState(root, files(root), "same"), cases(root, *ALL), results, coverage, previous=previous.inputs
    )
    assert inputs is not None
    run = RunResult(root, None, None, 0, results, [], CapturedOutput(), selection=Selection("selected", "edit"))
    update_snapshot(run, coverage, set(ALL), previous, inputs)


def measured_run(root: Path, sequence: int, *ids: str, target: str | None = None) -> Path:
    """
    Publish a run with deterministic ordering even on coarse filesystems.
    """
    runs = root / ".engtest/runs"
    before = set(runs.glob("*/run.json"))
    selection = Selection("full", "refresh")
    if target:
        selection = Selection("target", "explicit Target")
    if not ids:
        selection = Selection("selected", "unchanged", skipped=len(ALL))
    results = [TestResult(name, sequence, None) for name in ids]
    run = RunResult(root, target, None, 0, results, [], CapturedOutput(), selection=selection)
    write_diagnostics(run, RunCoverage([str(root)], 0))
    (manifest,) = set(runs.glob("*/run.json")) - before
    os.utime(manifest, (sequence, sequence))
    return manifest.relative_to(root)


def timings(root: Path) -> str:
    """
    Read the saved timing report.
    """
    stream = io.StringIO()
    with redirect_stdout(stream):
        report_saved_times(root)
    return stream.getvalue()


# --- Tests ---


def test_a_new_case_in_an_edited_test_file_keeps_selection_local() -> None:
    """
    An ordinary declaration runs with its file's cases and skips other files.
    """
    root = project()
    baseline = full_run(root)
    new = "test_other.py::test_new"
    with (root / "test_other.py").open("ab") as stream:
        stream.write(b"\n\n" + (DATA / "test_new.py.txt").read_bytes())

    selected = select(ProjectState(root, files(root), "same"), baseline, cases(root, *ALL, new))

    assert selected.mode == "selected"
    assert set(selected.included) == {OTHER, new}


@param("changed_constant.py.txt", "subject.py")
@param("pyproject.toml.txt", "pyproject.toml")
def test_discovery_or_configuration_changes_widen_selection(fixture: str, path: str) -> None:
    """
    Import-time Python changes and configuration invalidate the whole suite.
    """
    root = project()
    baseline = full_run(root)
    shutil.copy(DATA / fixture, root / path)

    selected = select(ProjectState(root, files(root), "same"), baseline, cases(root, *ALL))

    assert selected.mode == "full"
    assert path in selected.reason


def test_new_discovery_side_effects_widen_selection() -> None:
    """
    A new file that mutates an imported module can affect existing tests.
    """
    root = project()
    baseline = full_run(root)
    shutil.copy(DATA / "test_discovery_effect.py.txt", root / "test_discovery_effect.py")
    discovered = cases(root, *ALL, "test_discovery_effect.py::test_new")

    selected = select(ProjectState(root, files(root), "same"), baseline, discovered)

    assert selected.mode == "full"
    assert "test_discovery_effect.py" in selected.reason


def test_worker_change_invalidates_the_baseline() -> None:
    """
    Switching from serial to parallel execution forces a full run.
    """
    root = project()
    baseline = full_run(root, environment_signature(0))

    selected = select(ProjectState(root, files(root), environment_signature(2)), baseline, cases(root, *ALL))

    assert selected.mode == "full"
    assert "execution environment changed" in selected.reason


@param("CODEX_TOOL_CALL_ID", "selected", len(ALL))
@param("CODEX_TOOL_CALL_ID_SETTING", "full", 0)
def test_environment_variable_changes_control_baseline_reuse(variable: str, expected: str, skipped: int) -> None:
    """
    Exempt only the changing tool-call ID from the environment fingerprint.
    """
    root = project()
    with patch.dict(os.environ, {variable: "first"}):
        baseline = full_run(root, environment_signature(0))

    with patch.dict(os.environ, {variable: "second"}):
        selected = select(ProjectState(root, files(root), environment_signature(0)), baseline, cases(root, *ALL))

    assert selected.mode == expected
    assert selected.skipped == skipped


@param(True, {ROW})
@param(False, set())
def test_coverage_refreshes_after_successive_edits(keep_helper_edit: bool, expected: set[str]) -> None:
    """
    Reverting an edit restores the dropped dependency even when the original baseline matches.
    """
    root = project()
    full_run(root)
    original = load_snapshot(root)
    _drop_helper_dependency(root, keep_helper_edit)
    shutil.copy(DATA / "coverage_subject.py.txt", root / "subject.py")
    reverted = affected(root)

    rerun_row(root)

    refreshed = load_snapshot(root)
    repeat = affected(root)
    full_run(root)
    fresh = load_snapshot(root)
    assert set(reverted.included) == {ROW}
    assert refreshed is not None
    assert not refreshed.incomplete
    assert fresh is not None
    assert refreshed.files["coverage_helper.py"] == fresh.files["coverage_helper.py"]
    assert refreshed.files["subject.py"] == fresh.files["subject.py"]
    assert refreshed.files["test_other.py"] == fresh.files["test_other.py"]
    assert repeat.mode == "selected"
    assert set(repeat.included) == expected
    assert original is not None
    before = original.files["subject.py"][0]
    after = refreshed.files["subject.py"][0]
    assert (before["contexts"] != after["contexts"]) == keep_helper_edit
    assert (before["observed_branches"] != after["observed_branches"]) == keep_helper_edit
    assert (original.files["coverage_helper.py"] != refreshed.files["coverage_helper.py"]) == keep_helper_edit


@param("{")
@param("[" * 10_000 + "]" * 10_000)
def test_unreadable_snapshot_triggers_one_full_refresh(contents: str) -> None:
    """
    A complete refresh restores skipping after an unreadable snapshot.
    """
    root = project()
    full_run(root)
    path = root / SNAPSHOT
    path.write_text(contents)
    fallback = affected(root)

    full_run(root)

    repeat = affected(root)
    assert fallback.mode == "full"
    assert "coverage snapshot" in fallback.reason
    assert repeat.mode == "selected"
    assert repeat.skipped == len(ALL)


def test_skipped_run_preserves_snapshot_bytes() -> None:
    """
    Leave a valid snapshot untouched when all cases are skipped.
    """
    root = project()
    full_run(root)
    path = root / SNAPSHOT
    refreshed = path.read_bytes()
    repeat = affected(root)
    assert repeat.mode == "selected"
    assert repeat.skipped == len(ALL)
    run = RunResult(root, None, None, 0, [], [], CapturedOutput(), selection=repeat)

    update_snapshot(run, evidence(root, ()), set(ALL), load_snapshot(root, verify_source=False))

    assert path.read_bytes() == refreshed


def test_times_reuses_full_report_after_an_unchanged_run() -> None:
    """
    Show the latest measured run across skips, a Target and a refresh.
    """
    root = data.tempdir()
    full = measured_run(root, 1, *ALL)
    initial = timings(root)
    intro = "Latest run skipped all Test Cases. Showing timings from"
    measured_run(root, 2)
    unchanged = timings(root)
    measured_run(root, 3, SKIPPED, target=SKIPPED)
    targeted = timings(root)
    refreshed = measured_run(root, 4, *ALL)
    latest = timings(root)
    measured_run(root, 5)
    measured_run(root, 6)

    repeated = timings(root)

    assert {line.split()[-1] for line in initial.splitlines()[:-1]} == set(ALL)
    assert unchanged == f"{intro} {full.as_posix()}.\n{initial}"
    assert targeted == f"3.000 s  100.0%  {SKIPPED}\nTotal 3.000 s across 1 test\n"
    assert latest != initial
    assert repeated == f"{intro} {refreshed.as_posix()}.\n{latest}"


def test_empty_git_project_has_no_tests() -> None:
    """
    Empty Discovery in a Git checkout exits with code five, even with selection enabled.
    """
    root = data.tempdir()
    clean_env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    stream = io.StringIO()
    with patch.dict(os.environ, clean_env, clear=True):
        subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)

    with patch.dict(os.environ, clean_env, clear=True), chdir(root), redirect_stdout(stream):
        status = app(["-n", "0"])

    assert status == 5
    assert "No tests found" in stream.getvalue()


@param("ignored_file")
@param("empty_directory")
def test_unchanged_git_files_can_gain_a_glob_row(entry: str) -> None:
    """
    Git can omit new Parameter Rows created by Test Data globs.
    """
    root = project()
    inputs = root / "testdata"
    inputs.mkdir()
    baseline = full_run(root)
    saved = load_snapshot(root, verify_source=False)
    original = unchanged_cases(ProjectState(root, files(root), "same"), (), (root,), baseline, saved)
    _create_glob_entry(inputs, entry)

    repeated = unchanged_cases(ProjectState(root, files(root), "same"), (), (root,), baseline, saved)

    assert original == set(ALL)
    assert not repeated


def test_ignored_test_file_requires_discovery() -> None:
    """
    Search for ignored Test Files before trusting the saved Test IDs.
    """
    root = project()
    baseline = full_run(root)
    saved = load_snapshot(root, verify_source=False)
    current = files(root)
    shutil.copy(DATA / "test_new.py.txt", root / "test_ignored.py")

    repeated = unchanged_cases(ProjectState(root, current, "same"), (), (root,), baseline, saved)

    assert not repeated


def test_exact_repeat_requires_stable_inputs_and_the_same_scope() -> None:
    """
    Both the Full Run Baseline and last Coverage Snapshot must describe this run.
    """
    root = project()
    baseline = full_run(root)
    current = files(root)
    saved = load_snapshot(root, verify_source=False)
    assert saved is not None
    shutil.copy(DATA / "coverage_subject_b.py.txt", root / "subject.py")
    rerun_row(root)
    newer = load_snapshot(root, verify_source=False)

    assert not unchanged_cases(ProjectState(root, current, "other"), (), (root,), baseline, saved)
    assert not unchanged_cases(ProjectState(root, current, "same"), ("unit",), (root,), baseline, saved)
    assert not unchanged_cases(ProjectState(root, files(root), "same"), (), (root,), baseline, saved)
    assert not unchanged_cases(ProjectState(root, current, "same"), (), (root,), baseline, newer)


@param("missing")
@param("failed")
@param("partial")
@param("damaged")
def test_missing_or_incomplete_coverage_requires_discovery(state: str) -> None:
    """
    Never trust missing, failed or damaged coverage or cases without their own source.
    """
    root = project()
    baseline = full_run(root)
    current = files(root)
    saved = _unusable_snapshot(root, state)

    unchanged = unchanged_cases(ProjectState(root, current, "same"), (), (root,), baseline, saved)

    assert not unchanged


def test_shared_data_outside_git_prevents_skipping_discovery() -> None:
    """
    A nested Test File can use shared Test Data in an enclosing tests tree.
    """
    root = data.tempdir()
    directory = root / "tests/unit"
    directory.mkdir(parents=True)
    shutil.copy(DATA / "test_new.py.txt", directory / "test_new.py")
    current = {"tests/unit/test_new.py": files(directory)["test_new.py"]}
    shared = root / "tests/testdata"
    shared.mkdir()

    (shared / "ignored").touch()

    assert testdata_signature(root, current) is None


def test_optional_testdata_evidence_is_validated() -> None:
    """
    Read legacy baselines and reject malformed Test Data signatures.
    """
    baseline = full_run(project())
    legacy = dict(baseline)
    legacy.pop("testdata")

    assert valid_baseline(baseline)
    assert valid_baseline(legacy)
    assert valid_baseline({**legacy, "testdata": None})
    assert not valid_baseline({**legacy, "testdata": []})


# --- Failures ---


@param("missing")
@param("malformed")
def test_unusable_baseline_rejects_selection(problem: str) -> None:
    """
    Missing and malformed baselines both explain why selection is unavailable.
    """
    root = project()
    _prepare_baseline(root, problem)

    error = expect_error(ValueError, load_baseline, root)

    assert "baseline" in str(error)


def test_incomplete_full_run_discards_baseline() -> None:
    """
    Lost coverage prevents reusing even an earlier successful full run.
    """
    root = project()
    full_run(root)
    coverage = evidence(root, ALL)
    coverage.partial_reason = "trace lost"
    results = [TestResult(name, 0, None) for name in ALL]
    baseline = build_baseline(ProjectState(root, files(root), "same"), cases(root, *ALL), results, coverage)

    save_baseline(root, baseline)

    error = expect_error(ValueError, load_baseline, root)
    assert baseline is None
    assert "no full-run baseline" in str(error)
