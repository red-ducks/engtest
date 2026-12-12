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
from engtest.coverage_artifact import CoverageShard, FileCoverage, RunCoverage
from engtest.coverage_snapshot import (
    cached_case_count,
    load_snapshot,
    refresh_selection,
    unchanged_cases,
    update_snapshot,
)
from engtest.diagnostics import write_diagnostics
from engtest.discovery import TestCase
from engtest.execution import RunResult, TestResult
from engtest.git_snapshot import FileState, GitSnapshot
from engtest.selection import Selection, select
from engtest.selection_baseline import (
    Baseline,
    build_baseline,
    environment_signature,
    load_baseline,
    save_baseline,
    testdata_signature,
    valid_baseline,
)

DATA = Path(__file__).parent / "data" / "selection"
ROW = "test_rows.py::test_value[0]"
SKIPPED = "test_rows.py::test_value[1]"
OTHER = "test_other.py::test_unrelated"
ALL = (ROW, SKIPPED, OTHER)
SNAPSHOT = ".engtest/coverage-snapshot.json"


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


def test_a_new_case_in_an_edited_test_file_keeps_selection_local() -> None:
    """
    An ordinary declaration runs with its file's cases and skips other files.
    """
    root = project()
    baseline = full_run(root)
    new = "test_other.py::test_new"
    with (root / "test_other.py").open("ab") as stream:
        stream.write(b"\n\n" + (DATA / "test_new.py.txt").read_bytes())

    selected = select(root, files(root), baseline, "same", cases(root, *ALL, new))

    assert selected.mode == "selected"
    assert set(selected.included) == {OTHER, new}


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


def full_run(root: Path, environment: str = "same", *, suites: tuple[str, ...] = ()) -> Baseline:
    """
    Save a complete set of case dependencies and matching snapshot.
    """
    results = [TestResult(name, 1, None) for name in ALL]
    coverage = evidence(root, ALL)
    coverage.initial_testdata = testdata_signature(root, files(root))
    baseline = build_baseline(root, files(root), environment, cases(root, *ALL), results, coverage)
    assert baseline is not None
    (root / ".engtest").mkdir(exist_ok=True)
    if not suites:
        save_baseline(root, baseline)
    run = RunResult(root, None, None, 0, results, [], CapturedOutput(), suites=suites)
    update_snapshot(run, coverage, set(ALL), inputs=baseline)
    return baseline


@param("changed_constant.py.txt", "subject.py")
@param("pyproject.toml.txt", "pyproject.toml")
def test_discovery_or_configuration_changes_widen_selection(fixture: str, path: str) -> None:
    """
    Import-time Python changes and configuration invalidate the whole suite.
    """
    root = project()
    baseline = full_run(root)
    shutil.copy(DATA / fixture, root / path)

    selected = select(root, files(root), baseline, "same", cases(root, *ALL))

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

    selected = select(root, files(root), baseline, "same", discovered)

    assert selected.mode == "full"
    assert "test_discovery_effect.py" in selected.reason


@param("missing")
@param("malformed")
def test_unusable_baseline_rejects_selection(problem: str) -> None:
    """
    Missing and malformed baselines both explain why selection is unavailable.
    """
    root = project()
    if problem == "malformed":
        full_run(root)
        (root / ".engtest/selection-baseline.json").write_text("{")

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

    baseline = build_baseline(root, files(root), "same", cases(root, *ALL), results, coverage)
    save_baseline(root, baseline)
    error = expect_error(ValueError, load_baseline, root)

    assert baseline is None
    assert "no full-run baseline" in str(error)


def test_worker_change_invalidates_the_baseline() -> None:
    """
    Switching from serial to parallel execution forces a full run.
    """
    root = project()
    baseline = full_run(root, environment_signature(0))

    selected = select(root, files(root), baseline, environment_signature(2), cases(root, *ALL))

    assert selected.mode == "full"
    assert "execution environment changed" in selected.reason


@param("CODEX_TOOL_CALL_ID", "selected")
@param("CODEX_TOOL_CALL_ID_SETTING", "full")
def test_environment_variable_changes_control_baseline_reuse(variable: str, expected: str) -> None:
    """
    Exempt only the changing tool-call ID from the environment fingerprint.
    """
    root = project()
    with patch.dict(os.environ, {variable: "first"}):
        baseline = full_run(root, environment_signature(0))

    with patch.dict(os.environ, {variable: "second"}):
        selected = select(root, files(root), baseline, environment_signature(0), cases(root, *ALL))

    assert selected.mode == expected
    assert selected.skipped == (len(ALL) if expected == "selected" else 0)


def affected(root: Path) -> Selection:
    """
    Check the original baseline and then the latest coverage inputs.
    """
    current = files(root)
    discovered = cases(root, *ALL)
    selected = select(root, current, load_baseline(root), "same", discovered)
    previous = load_snapshot(root, verify_source=False)
    return refresh_selection(root, current, "same", discovered, selected, previous)


def rerun_row(root: Path, *, helper: bool = True) -> None:
    """
    Replace one row's evidence without updating the full-run baseline.
    """
    previous = load_snapshot(root, verify_source=False)
    assert previous is not None and previous.inputs is not None
    results = [TestResult(ROW, 1, None)]
    coverage = evidence(root, (ROW,), helper=helper)
    coverage.initial_testdata = testdata_signature(root, files(root))
    inputs = build_baseline(root, files(root), "same", cases(root, *ALL), results, coverage, previous=previous.inputs)
    assert inputs is not None
    run = RunResult(root, None, None, 0, results, [], CapturedOutput(), selection=Selection("selected", "edit"))
    update_snapshot(run, coverage, set(ALL), previous, inputs)


@param(True)
@param(False)
def test_coverage_refreshes_after_successive_edits(keep_helper_edit: bool) -> None:
    """
    Reverting an edit restores the dropped dependency even when the original baseline matches.
    """
    root = project()
    full_run(root)
    original = load_snapshot(root)
    shutil.copy(DATA / "coverage_subject_b.py.txt", root / "subject.py")
    if keep_helper_edit:
        shutil.copy(DATA / "coverage_helper_changed.py.txt", root / "coverage_helper.py")
    first = affected(root)
    rerun_row(root)
    shutil.copy(DATA / "coverage_subject_c.py.txt", root / "subject.py")
    second = affected(root)
    rerun_row(root, helper=False)
    dropped = load_snapshot(root)
    shutil.copy(DATA / "coverage_subject.py.txt", root / "subject.py")

    reverted = affected(root)
    rerun_row(root)
    refreshed = load_snapshot(root)
    repeat = affected(root)
    full_run(root)
    fresh = load_snapshot(root)

    assert set(first.included) == set(second.included) == set(reverted.included) == {ROW}
    assert dropped is not None and "coverage_helper.py" not in dropped.files
    assert refreshed is not None and not refreshed.incomplete
    assert fresh is not None and refreshed.files["coverage_helper.py"] == fresh.files["coverage_helper.py"]
    assert refreshed.files["subject.py"] == fresh.files["subject.py"]
    assert refreshed.files["test_other.py"] == fresh.files["test_other.py"]
    assert repeat.mode == "selected"
    assert set(repeat.included) == ({ROW} if keep_helper_edit else set())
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
    A complete refresh restores skipping without rewriting a valid snapshot.
    """
    root = project()
    full_run(root)
    path = root / SNAPSHOT
    path.write_text(contents)

    fallback = affected(root)
    full_run(root)
    refreshed = path.read_bytes()
    repeat = affected(root)
    run = RunResult(root, None, None, 0, [], [], CapturedOutput(), selection=repeat)
    update_snapshot(run, evidence(root, ()), set(ALL), load_snapshot(root, verify_source=False))

    assert fallback.mode == "full" and "coverage snapshot" in fallback.reason
    assert repeat.mode == "selected" and repeat.skipped == len(ALL)
    assert path.read_bytes() == refreshed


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
    from engtest.times_report import report_saved_times

    stream = io.StringIO()
    with redirect_stdout(stream):
        report_saved_times(root)
    return stream.getvalue()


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
    from engtest._commands import app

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
    original = unchanged_cases(root, files(root), "same", (), (root,), baseline, saved)

    if entry == "empty_directory":
        (inputs / entry).mkdir()
    if entry == "ignored_file":
        (inputs / entry).touch()
    repeated = unchanged_cases(root, files(root), "same", (), (root,), baseline, saved)

    assert original == set(ALL)
    assert not repeated
    assert not cached_case_count(root, files(root), "same", (), (root,))


def test_ignored_test_file_requires_discovery() -> None:
    """
    Search for ignored Test Files before trusting the saved Test IDs.
    """
    root = project()
    baseline = full_run(root)
    saved = load_snapshot(root, verify_source=False)
    current = files(root)

    shutil.copy(DATA / "test_new.py.txt", root / "test_ignored.py")
    repeated = unchanged_cases(root, current, "same", (), (root,), baseline, saved)

    assert not repeated
    assert not cached_case_count(root, current, "same", (), (root,))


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

    assert not unchanged_cases(root, current, "other", (), (root,), baseline, saved)
    assert not unchanged_cases(root, current, "same", ("unit",), (root,), baseline, saved)
    assert not unchanged_cases(root, files(root), "same", (), (root,), baseline, saved)
    assert not unchanged_cases(root, current, "same", (), (root,), baseline, newer)
    assert not cached_case_count(root, files(root), "same", (), (root,))


def test_missing_or_incomplete_coverage_requires_discovery() -> None:
    """
    Never trust missing, failed or damaged coverage or cases without their own source.
    """
    root = project()
    baseline = full_run(root)
    current = files(root)
    saved = load_snapshot(root, verify_source=False)
    assert saved is not None and saved.inputs is not None

    missing = unchanged_cases(root, current, "same", (), (root,), baseline, None)
    saved.incomplete = True
    failed = unchanged_cases(root, current, "same", (), (root,), baseline, saved)
    saved.incomplete = False
    saved.files.pop("test_other.py")
    partial = unchanged_cases(root, current, "same", (), (root,), baseline, saved)
    (root / SNAPSHOT).write_bytes(b"{")
    damaged = load_snapshot(root, verify_source=False)

    assert not missing
    assert not failed
    assert not partial
    assert not unchanged_cases(root, current, "same", (), (root,), baseline, damaged)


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


@param(())
@param(("unit",))
def test_first_repeat_can_skip_without_decoding_coverage(suites: tuple[str, ...]) -> None:
    """
    A complete run immediately supplies a compact count for its own scope.
    """
    root = project()
    full_run(root, suites=suites)

    count = cached_case_count(root, files(root), "same", suites, (root,))

    assert count == 3


def test_ineligible_case_does_not_supply_a_cached_count() -> None:
    """
    Partial evidence can omit a case dependency present in the original run.
    """
    root = project()
    baseline = full_run(root)
    baseline["cases"][ROW].append("deleted.py")
    run = RunResult(root, None, None, 0, [], [], CapturedOutput(), suites=("unit",))

    update_snapshot(run, evidence(root, ALL), set(ALL), inputs=baseline)

    assert not cached_case_count(root, files(root), "same", ("unit",), (root,))


@param("coverage-snapshot.json")
@param("selection-baseline.json")
@param("coverage-snapshot.selection")
def test_missing_or_changed_evidence_prevents_cached_skips(filename: str) -> None:
    """
    Check actual bytes, including the cached count, even if metadata matches.
    """
    root = project()
    full_run(root)
    path = root / ".engtest" / filename
    original = path.read_bytes()
    times = path.stat()

    path.write_bytes(original.replace(b'"count": 3', b'"count": 9').replace(b'"same"', b'"diff"'))
    os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
    changed = cached_case_count(root, files(root), "same", (), (root,))
    path.unlink()
    missing = cached_case_count(root, files(root), "same", (), (root,))

    assert not changed
    assert not missing


def test_cached_count_requires_the_same_scope_environment_and_git_state() -> None:
    """
    A complete snapshot in another scope or with other inputs cannot support a skip.
    """
    root = project()
    full_run(root, suites=("unit",))
    current = files(root)

    shutil.copy(DATA / "coverage_subject_b.py.txt", root / "subject.py")

    assert not cached_case_count(root, current, "other", ("unit",), (root,))
    assert not cached_case_count(root, current, "same", ("other",), (root,))
    assert not cached_case_count(root, files(root), "same", ("unit",), (root,))


def test_incomplete_snapshot_invalidates_the_previous_count() -> None:
    """
    An incomplete refresh prevents reuse even when every project input still matches.
    """
    root = project()
    baseline = full_run(root)
    count = cached_case_count(root, files(root), "same", (), (root,))
    run = RunResult(root, None, None, 0, [], [], CapturedOutput())
    partial = evidence(root, ALL)
    partial.partial_reason = "worker failed"

    update_snapshot(run, partial, set(ALL), inputs=baseline)

    assert count == 3
    assert not cached_case_count(root, files(root), "same", (), (root,))
