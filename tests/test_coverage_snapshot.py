"""
Exercise suite snapshot replacement and invalidation.
"""

import hashlib
import json
import pathlib

from engtest import data, param
from engtest.capture import CapturedOutput
from engtest.coverage_artifact import CoverageShard, FileCoverage, RunCoverage
from engtest.coverage_snapshot import load_snapshot, update_snapshot
from engtest.execution import RunResult, TestResult
from engtest.git_snapshot import FileState
from engtest.selection import Selection
from engtest.selection_baseline import BASELINE_VERSION, Baseline

FIRST = "test_cases.py::test_value[0]"
SECOND = "test_cases.py::test_value[1]"


# --- Helpers ---


def _record(
    root: pathlib.Path,
    selected: bool,
    discovered: set[str],
    *executed: str,
    unavailable: bool = False,
    inputs: Baseline | None = None,
) -> None:
    """
    Model two independent rows in the same observed file.
    """
    selection = Selection("selected" if selected else "full", "fixture")
    results = [TestResult(test_id, 0, None) for test_id in executed]
    run = RunResult(root, None, None, 0, results, [], CapturedOutput(), selection=selection)
    source = root / "test_cases.py"
    source.touch()
    (root / ".engtest").mkdir(exist_ok=True)
    owners = ["case:" + test_id for test_id in executed]
    record = FileCoverage(
        sha256_at_export=hashlib.sha256(source.read_bytes()).hexdigest(),
        contexts={owner: [1] for owner in owners},
        observed_arcs={owner: [(-1, 1)] for owner in owners},
        possible_branches=[],
        observed_branches={owner: [] for owner in owners},
    )
    shard = CoverageShard(id="serial", files={source.name: record})
    coverage = RunCoverage([str(root)], 0, [shard], unavailable="trace lost" if unavailable else None)
    coverage.initial_digests[source.name] = record["sha256_at_export"]
    update_snapshot(run, coverage, discovered, load_snapshot(root, verify_source=False) if selected else None, inputs)


def _damage_snapshot(root: pathlib.Path, problem: str) -> None:
    """
    Corrupt the saved snapshot while preserving the checksum for schema errors.
    """
    path = root / ".engtest/coverage-snapshot.json"
    payload = json.loads(path.read_bytes())
    if problem in {"version", "shape"}:
        del payload["checksum"]
        if problem == "version":
            payload["version"] = 999
        if problem == "shape":
            payload["files"] = []
        payload["checksum"] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if problem == "damage":
        payload["incomplete"] = True
    path.write_text("{" if problem == "truncated" else json.dumps(payload), encoding="utf-8")


# --- Tests ---


@param(True)
@param(False)
def test_removed_row_cannot_contribute_after_discovery(selected: bool) -> None:
    """
    Drop vanished Test IDs even if the file bytes did not change.
    """
    root = data.tempdir()
    _record(root, False, {FIRST, SECOND}, FIRST, SECOND)

    _record(root, selected, {SECOND}, SECOND)

    saved = load_snapshot(root)
    assert saved is not None
    assert not saved.incomplete
    assert len(saved.files["test_cases.py"]) == 1
    assert saved.files["test_cases.py"][0]["contexts"] == {"case:" + SECOND: [1]}


def test_unmeasured_rerun_invalidates_just_the_executed_case() -> None:
    """
    Avoid showing old hits after losing the tracer on a selected rerun.
    """
    root = data.tempdir()
    _record(root, False, {FIRST, SECOND}, FIRST, SECOND)

    _record(root, True, {FIRST, SECOND}, FIRST, unavailable=True)

    saved = load_snapshot(root)
    assert saved is not None
    assert saved.incomplete
    assert saved.files["test_cases.py"][0]["contexts"] == {"case:" + SECOND: [1]}


def test_changed_recorded_data_invalidates_its_saved_case() -> None:
    """
    Keep other cases' hits when a recorded Test Data dependency becomes stale.
    """
    root = data.tempdir()
    fixture = root / "fixture.txt"
    fixture.touch()
    state = FileState(digest=hashlib.sha256(b"").hexdigest(), index=None, executable=False)
    inputs = Baseline(
        version=BASELINE_VERSION,
        environment="fixture",
        files={fixture.name: state},
        cases={FIRST: [fixture.name], SECOND: []},
        discovery={},
    )
    _record(root, False, {FIRST, SECOND}, FIRST, SECOND, inputs=inputs)
    fixture.write_text("changed", encoding="utf-8")

    saved = load_snapshot(root)

    assert saved is not None
    assert saved.incomplete
    assert saved.stale == {fixture.name}
    assert saved.files["test_cases.py"][0]["contexts"] == {"case:" + SECOND: [1]}


# --- Failures ---


@param("version")
@param("damage")
@param("truncated")
@param("shape")
def test_bad_snapshot_does_not_supply_skipped_cases(problem: str) -> None:
    """
    Reject unknown versions independently of checksum and decoding failures.
    """
    root = data.tempdir()
    _record(root, False, {FIRST, SECOND}, FIRST, SECOND)
    _damage_snapshot(root, problem)

    _record(root, True, {FIRST, SECOND}, SECOND)

    saved = load_snapshot(root)
    assert saved is not None
    assert saved.incomplete
    assert saved.files["test_cases.py"][0]["contexts"] == {"case:" + SECOND: [1]}
