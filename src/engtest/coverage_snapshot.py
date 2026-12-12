"""
Maintain suite coverage independently of run diagnostics and test selection.
"""

import hashlib
import json
import pathlib
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from engtest.coverage_artifact import FileCoverage, RunCoverage
from engtest.git_snapshot import read_snapshot_bytes

if TYPE_CHECKING:
    from engtest.execution import RunResult
    from engtest.git_snapshot import GitSnapshot

CoverageByFile = dict[str, list[FileCoverage]]
VERSION = 1


@dataclass
class Snapshot:
    files: CoverageByFile
    incomplete: bool
    stale: set[str]


def _path(root: pathlib.Path) -> pathlib.Path:
    """
    Locate the suite snapshot next to the selection baseline.
    """
    return root / ".engtest" / "coverage-snapshot.json"


def _owners(files: CoverageByFile) -> set[str]:
    """
    Include arc-only observations when identifying contributions.
    """
    return {
        owner
        for records in files.values()
        for record in records
        for owner in record["contexts"].keys() | record["observed_arcs"].keys()
    }


def _filtered(record: FileCoverage, owners: set[str]) -> FileCoverage:
    """
    Keep lines, raw arcs and branch attribution together for each owner.
    """
    return FileCoverage(
        sha256_at_export=record["sha256_at_export"],
        possible_branches=record["possible_branches"],
        contexts={key: hits for key, hits in record["contexts"].items() if key in owners},
        observed_arcs={key: arcs for key, arcs in record["observed_arcs"].items() if key in owners},
        observed_branches={key: arcs for key, arcs in record["observed_branches"].items() if key in owners},
    )


def retain_owners(files: CoverageByFile, owners: set[str]) -> CoverageByFile:
    """
    Filter whole contributions without changing observations used by thresholds.
    """
    retained: CoverageByFile = defaultdict(list)
    for name, records in files.items():
        for record in records:
            kept = _filtered(record, owners)
            if kept["contexts"] or kept["observed_arcs"]:
                retained[name].append(kept)
    return retained


def verify_snapshot(root: pathlib.Path, files: CoverageByFile, incomplete: bool) -> Snapshot:
    """
    Invalidate whole owners when any observed dependency has changed.
    """
    stale = set()
    for name, records in files.items():
        digests = {record["sha256_at_export"] for record in records}
        if len(digests) != 1 or read_snapshot_bytes(root / name, digests.pop()) is None:
            stale.add(name)
    if stale:
        invalid = _owners({name: files[name] for name in stale})
        files = retain_owners(files, case_owners(files) - invalid)
    return Snapshot(files, incomplete or bool(stale), stale)


def _checksum(payload: dict[str, object]) -> str:
    """
    Detect missing records or damaged context maps before reusing any saved hits.
    """
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def load_snapshot(root: pathlib.Path) -> Snapshot | None:
    """
    Recheck source bytes even if the user has not run any tests since editing.
    """
    try:
        payload = json.loads(_path(root).read_bytes())
        if payload.pop("checksum") != _checksum(payload) or payload["version"] != VERSION:
            raise ValueError("unsupported coverage snapshot")
        return verify_snapshot(root, payload["files"], payload["incomplete"])
    except FileNotFoundError:
        return None
    except (ValueError, AttributeError, TypeError, KeyError):
        return Snapshot({}, True, set())


def initial_digests(roots: list[str], snapshot: "GitSnapshot | None") -> dict[str, str | None]:
    """
    Reuse Git evidence or fingerprint Python sources before non-Git and targeted runs.
    """
    from engtest.coverage_thresholds import source_digests

    if snapshot is not None:
        return {name: state["digest"] for name, state in snapshot.items()}
    digests: dict[str, str | None] = {}
    for directory in roots:
        root = pathlib.Path(directory)
        try:
            sources = source_digests(root, pathlib.Path("."))
        except (OSError, ValueError, RuntimeError):
            continue
        for name, digest in sources.items():
            label = name if directory == roots[0] else (root / name).as_posix()
            digests[label] = digest
    return digests


def _current(run: "RunResult", coverage: RunCoverage) -> Snapshot:
    """
    Collect current observations without mutating the run used for thresholds.
    """
    files: CoverageByFile = defaultdict(list)
    if coverage.unavailable or coverage.partial_reason:
        return Snapshot({}, True, set())
    for shard in coverage.shards:
        for name, record in shard["files"].items():
            if coverage.initial_digests.get(name) != record["sha256_at_export"]:
                return Snapshot({}, True, set())
            files[name].append(record)
    incomplete = bool(run.discovery_errors) or any(test.failure for test in run.tests)
    return verify_snapshot(run.root, files, incomplete)


def case_owners(files: CoverageByFile) -> set[str]:
    """
    Separate stable Test IDs from run-specific contexts.
    """
    return {owner for owner in _owners(files) if owner.startswith("case:")}


def update_snapshot(run: "RunResult", coverage: RunCoverage, discovered: set[str]) -> None:
    """
    Replace rerun cases and Discovery, preserving only valid skipped cases.
    """
    selected = run.selection is not None and run.selection.mode == "selected"
    expected = {"case:" + test_id for test_id in discovered}
    previous = load_snapshot(run.root) if selected or run.target is not None else None
    keep = case_owners(previous.files) if previous else set()
    if selected and not run.tests and not run.discovery_errors and keep <= expected:
        return
    current = _current(run, coverage)
    if previous:
        if selected:
            keep.intersection_update(expected)
        keep.difference_update("case:" + test.id for test in run.tests)
        _add_skipped(current.files, previous.files, keep, targeted=run.target is not None)
    # Target discovery cannot establish complete suite import coverage.
    current.incomplete |= run.target is not None
    current.incomplete |= not expected or not expected.issubset(_owners(current.files))
    path = _path(run.root)
    payload: dict[str, object] = {"version": VERSION, "files": current.files, "incomplete": current.incomplete}
    payload["checksum"] = _checksum(payload)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temporary = pathlib.Path(directory) / path.name
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        temporary.replace(path)


def _add_skipped(current: CoverageByFile, previous: CoverageByFile, keep: set[str], *, targeted: bool) -> None:
    """
    Preserve skipped cases and verified imports outside the Target's observed files.
    """
    if targeted and current:
        untouched = {name: records for name, records in previous.items() if name not in current}
        current.update(retain_owners(untouched, {"discovery", "worker-discovery"}))
    for name, records in retain_owners(previous, keep).items():
        current.setdefault(name, []).extend(records)
