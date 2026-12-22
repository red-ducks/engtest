"""
Maintain suite coverage independently of run diagnostics and test selection.
"""

import hashlib
import json
import pathlib
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, TypeGuard

from engtest.coverage_artifact import FileCoverage, RunCoverage
from engtest.discovery import Discovery, iter_test_files
from engtest.git_snapshot import read_snapshot_bytes
from engtest.selection import Selection, select
from engtest.selection_baseline import testdata_signature, valid_baseline

if TYPE_CHECKING:
    from engtest.discovery import TestCase
    from engtest.execution import RunResult
    from engtest.git_snapshot import GitSnapshot
    from engtest.selection_baseline import Baseline, ProjectState

CoverageByFile = dict[str, list[FileCoverage]]
SnapshotScope = Literal["project", "default", "explicit"]
VERSION = 2


@dataclass
class Snapshot:
    files: CoverageByFile
    incomplete: bool
    stale: set[str]
    inputs: "Baseline | None" = None
    suites: tuple[str, ...] = ()


def _scope_path(root: pathlib.Path) -> pathlib.Path:
    """
    Locate the marker for the latest suite report.
    """
    return root / ".engtest" / "coverage-scope"


def latest_scope(root: pathlib.Path) -> SnapshotScope:
    """
    Default to project reports for snapshots saved before suite reporting.
    """
    path = _scope_path(root)
    try:
        value = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "project"
    if value in ("default", "explicit"):
        return value
    raise ValueError("unknown coverage scope")


def _path(root: pathlib.Path, scope: SnapshotScope) -> pathlib.Path:
    """
    Locate the suite snapshot next to the selection baseline.
    """
    prefix = "" if scope == "project" else f"{scope}-"
    return root / ".engtest" / f"{prefix}coverage-snapshot.json"


def _owners(files: CoverageByFile) -> set[str]:
    """
    Include arc-only observations when identifying contributions.
    """
    records = (record for group in files.values() for record in group)
    return {owner for record in records for owner in record["contexts"].keys() | record["observed_arcs"].keys()}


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


def verify_snapshot(
    root: pathlib.Path, files: CoverageByFile, incomplete: bool, inputs: "Baseline | None" = None
) -> Snapshot:
    """
    Invalidate whole owners when any observed dependency has changed.
    """
    stale = set()
    for name, records in files.items():
        digests = {record["sha256_at_export"] for record in records}
        if len(digests) != 1 or read_snapshot_bytes(root / name, digests.pop()) is None:
            stale.add(name)
    invalid = _owners({name: files[name] for name in stale})
    if inputs is not None:
        stale_data = _stale_data_paths(root, files, inputs)
        invalid.update("case:" + case for case, paths in inputs["cases"].items() if stale_data.intersection(paths))
        stale.update(stale_data)
    if stale:
        files = retain_owners(files, case_owners(files) - invalid)
    return Snapshot(files, incomplete or bool(stale), stale)


def _stale_data_paths(root: pathlib.Path, files: CoverageByFile, inputs: "Baseline") -> set[str]:
    """
    Check recorded dependencies that have no source observations of their own.
    """
    data_paths = {path for paths in inputs["cases"].values() for path in paths if path not in files}
    return {path for path in data_paths if read_snapshot_bytes(root / path, inputs["files"][path]["digest"]) is None}


def _checksum(payload: dict[str, object]) -> str:
    """
    Detect missing records or damaged context maps before reusing any saved hits.
    """
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def load_snapshot(
    root: pathlib.Path, *, verify_source: bool = True, scope: SnapshotScope = "project"
) -> Snapshot | None:
    """
    Recheck source bytes even if the user has not run any tests since editing.
    """
    try:
        payload = json.loads(_path(root, scope).read_bytes())
        if payload.pop("checksum") != _checksum(payload) or payload["version"] not in {1, VERSION}:
            raise ValueError("unsupported coverage snapshot")
        files, incomplete = payload["files"], payload["incomplete"]
        if not _valid_files(files) or type(incomplete) is not bool:
            raise ValueError("invalid coverage snapshot records")
        inputs = payload.get("inputs") if payload["version"] == VERSION else None
        inputs = inputs if valid_baseline(inputs) else None
        suites = tuple(payload.get("suites", ()))
        if not verify_source:
            return Snapshot(files, incomplete, set(), inputs, suites)
        snapshot = verify_snapshot(root, files, incomplete, inputs)
        snapshot.suites = suites
        return snapshot
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError, TypeError, KeyError, RecursionError):
        return Snapshot({}, incomplete=True, stale=set())


def _valid_files(files: object) -> TypeGuard[CoverageByFile]:
    """
    Reject invalid file records before selection uses their source and owner maps.
    """
    return isinstance(files, dict) and all(
        isinstance(records, list) and records and all(_valid_record(record) for record in records)
        for records in files.values()
    )


def _valid_record(record: object) -> bool:
    """
    Check the maps and identity required when retaining file observations.
    """
    return (
        isinstance(record, dict)
        and isinstance(record.get("sha256_at_export"), str)
        and "possible_branches" in record
        and all(isinstance(record.get(key), dict) for key in ("contexts", "observed_arcs", "observed_branches"))
    )


def unchanged_cases(
    project: "ProjectState",
    suites: tuple[str, ...],
    directories: tuple[pathlib.Path, ...],
    baseline: "Baseline",
    saved: Snapshot | None,
) -> set[str]:
    """
    Prove an exact repeat without loading Test Files or narrowing project evidence.
    """
    if saved is None or saved.incomplete:
        return set()
    if saved.suites != suites or saved.inputs != baseline:
        return set()
    if baseline["environment"] != project.environment or baseline["files"] != project.files:
        return set()
    root, files = project.root, project.files
    cases = baseline["cases"]
    if not cases or case_owners(saved.files) != {"case:" + name for name in cases}:
        return set()
    test_paths = _verified_test_paths(files, saved, baseline)
    if not test_paths:
        return set()

    if not _matches_test_paths(root, suites, directories, test_paths):
        return set()
    if not baseline.get("testdata") or baseline["testdata"] != testdata_signature(root, files):
        return set()
    return set(cases)


def _matches_test_paths(
    root: pathlib.Path, suites: tuple[str, ...], directories: tuple[pathlib.Path, ...], test_paths: set[str]
) -> bool:
    """
    Include ignored tests and virtual environment markers in directory Discovery.
    """
    walk = Discovery(suite_scoped=bool(suites))
    current = {path.relative_to(root).as_posix() for path in iter_test_files(root, directories, walk)}
    return not walk.errors and current == test_paths


def _verified_test_paths(files: "GitSnapshot", saved: Snapshot, baseline: "Baseline") -> set[str]:
    """
    Check each observed source and every case's own Test File against Git evidence.
    """
    for name, records in saved.files.items():
        if name not in files or any(record["sha256_at_export"] != files[name]["digest"] for record in records):
            return set()
    test_paths = set()
    for test_id, dependencies in baseline["cases"].items():
        name = test_id.partition("::")[0]
        if name not in dependencies or any(not files[path]["digest"] for path in dependencies):
            return set()
        test_paths.add(name)

    return test_paths


def refresh_selection(
    project: "ProjectState",
    cases: list["TestCase"],
    selection: "Selection",
    saved: Snapshot | None,
    *,
    suite_scoped: bool = False,
) -> "Selection":
    """
    Widen affected-test selection when saved coverage has different inputs.
    """
    if saved is None or saved.inputs is None or saved.incomplete:
        return Selection("full", "the coverage snapshot has no complete input evidence")
    refresh = select(project, saved.inputs, cases)
    if refresh.mode == "full":
        return Selection("full", f"coverage refresh requires a full run: {refresh.reason}")
    included = dict(selection.included)
    for test_id, reason in refresh.included.items():
        included.setdefault(test_id, f"coverage refresh: {reason}")
    skipped = {"case:" + case.id for case in cases if case.id not in included}
    narrowing = suite_scoped and not saved.suites
    if reason := _refresh_reason(project.root, saved, skipped, has_included=bool(included), narrowing=narrowing):
        return Selection("full", reason)
    return Selection("selected", selection.reason, included, len(skipped))


def _refresh_reason(
    root: pathlib.Path, saved: Snapshot, skipped: set[str], *, has_included: bool, narrowing: bool
) -> str | None:
    """
    Require a full refresh if skipped cases or shared worker hits cannot be reused.
    """
    verified = verify_snapshot(root, saved.files, saved.incomplete)
    owners = case_owners(verified.files)
    unsafe_skip = not narrowing and not has_included and (verified.stale or owners != skipped)
    if skipped - owners or unsafe_skip:
        return "stale coverage could not be attributed to affected Test Cases"
    if skipped and (has_included or narrowing):
        return _worker_refresh_reason(saved.files)
    return None


def _worker_refresh_reason(files: CoverageByFile) -> str | None:
    """
    Require fresh Discovery when skipped workers could leave gaps in a new report.
    """
    try:
        if any(_has_worker_only_hits(records) for records in files.values()):
            return "coverage refresh requires complete worker Discovery"
    except TypeError:
        return "the coverage snapshot has invalid Discovery evidence"
    return None


def _has_worker_only_hits(records: list[FileCoverage]) -> bool:
    """
    Detect shared worker evidence a subset run may no longer collect.
    """
    parent_lines = {line for record in records for line in record["contexts"].get("discovery", ())}
    parent_arcs = {tuple(arc) for record in records for arc in record["observed_arcs"].get("discovery", ())}
    for record in records:
        if set(record["contexts"].get("worker-discovery", ())) - parent_lines:
            return True
        if any(tuple(arc) not in parent_arcs for arc in record["observed_arcs"].get("worker-discovery", ())):
            return True
    return False


def initial_digests(roots: list[str], snapshot: "GitSnapshot | None") -> dict[str, str | None]:
    """
    Reuse Git evidence or fingerprint Python sources before non-Git and targeted runs.
    """
    # Reading saved snapshots does not require Coverage.py.
    from engtest.coverage_thresholds import source_digests  # noqa: PLC0415

    if snapshot is not None:
        return {name: state["digest"] for name, state in snapshot.items()}
    digests: dict[str, str | None] = {}
    for directory in roots:
        root = pathlib.Path(directory)
        try:
            sources = source_digests(root, pathlib.Path("."))
        except (OSError, ValueError, RuntimeError):
            continue
        if directory == roots[0]:
            digests.update(sources)
            continue
        digests.update({(root / name).as_posix(): digest for name, digest in sources.items()})
    return digests


def _current(run: "RunResult", coverage: RunCoverage) -> Snapshot:
    """
    Collect current observations without mutating the run used for thresholds.
    """
    files: CoverageByFile = defaultdict(list)
    if coverage.unavailable or coverage.partial_reason:
        return Snapshot({}, incomplete=True, stale=set())
    for shard in coverage.shards:
        for name, record in shard["files"].items():
            if coverage.initial_digests.get(name) != record["sha256_at_export"]:
                return Snapshot({}, incomplete=True, stale=set())
            files[name].append(record)
    incomplete = bool(run.discovery_errors) or any(test.failure for test in run.tests)
    return verify_snapshot(run.root, files, incomplete)


def case_owners(files: CoverageByFile) -> set[str]:
    """
    Separate stable Test IDs from run-specific contexts.
    """
    return {owner for owner in _owners(files) if owner.startswith("case:")}


def _matches_snapshot(previous: Snapshot | None, suites: tuple[str, ...], expected: set[str]) -> bool:
    """
    Check whether the saved coverage belongs to exactly the requested cases.
    """
    return previous is not None and previous.suites == suites and case_owners(previous.files) == expected


def update_snapshot(
    run: "RunResult",
    coverage: RunCoverage,
    discovered: set[str],
    previous: Snapshot | None = None,
    inputs: "Baseline | None" = None,
) -> None:
    """
    Replace rerun cases and Discovery, preserving only valid skipped cases.
    """
    selected = run.selection is not None and run.selection.mode == "selected"
    expected = {"case:" + test_id for test_id in discovered}
    no_work = selected and not run.tests and not run.discovery_errors
    if no_work and _matches_snapshot(previous, run.suites, expected):
        _activate_scope(run.root, "default" if run.suites else "project")
        return
    previous = _previous_snapshot(run, previous)
    current = _updated_coverage(run, coverage, previous, expected, selected=selected)
    # Target discovery cannot establish complete suite import coverage.
    current.incomplete |= run.target is not None
    current.incomplete |= not expected or not expected.issubset(_owners(current.files))
    _publish_snapshot(run, current, inputs)
    if not run.suites and not selected and run.target is None:
        _path(run.root, "default").unlink(missing_ok=True)


def _updated_coverage(
    run: "RunResult", coverage: RunCoverage, previous: Snapshot | None, expected: set[str], *, selected: bool
) -> Snapshot:
    """
    Combine new observations with evidence for skipped cases still in scope.
    """
    keep = case_owners(previous.files) if previous else set()
    current = _current(run, coverage)
    if previous is None:
        return current
    if selected:
        keep.intersection_update(expected)
    keep.difference_update("case:" + test.id for test in run.tests)
    _add_skipped(current.files, previous.files, keep, targeted=run.target is not None)
    return current


def _previous_snapshot(run: "RunResult", previous: Snapshot | None) -> Snapshot | None:
    """
    Load project coverage for Targets or recheck the supplied suite snapshot.
    """
    if run.target is not None:
        return load_snapshot(run.root)
    if previous is None:
        return None
    return verify_snapshot(run.root, previous.files, previous.incomplete)


def _publish_snapshot(run: "RunResult", current: Snapshot, inputs: "Baseline | None") -> None:
    """
    Keep one snapshot per scope and switch reports only after replacing its evidence.
    """
    scope: SnapshotScope = "project"
    if run.suites:
        scope = "explicit" if run.suite_override is not None else "default"
    path = _path(run.root, scope)
    payload: dict[str, object] = {
        "version": VERSION,
        "suites": run.suites,
        "files": current.files,
        "incomplete": current.incomplete,
        "inputs": None if current.incomplete else inputs,
    }
    payload["checksum"] = _checksum(payload)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temporary = pathlib.Path(directory) / path.name
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        temporary.replace(path)
    _activate_scope(run.root, scope)


def _activate_scope(root: pathlib.Path, scope: SnapshotScope) -> None:
    """
    Switch the report without rewriting unchanged observations.
    """
    marker = _scope_path(root)
    if scope == "project":
        marker.unlink(missing_ok=True)
        return
    with tempfile.TemporaryDirectory(dir=marker.parent) as directory:
        temporary = pathlib.Path(directory) / marker.name
        temporary.write_text(scope, encoding="utf-8")
        temporary.replace(marker)


def _add_skipped(current: CoverageByFile, previous: CoverageByFile, keep: set[str], *, targeted: bool) -> None:
    """
    Preserve skipped cases and verified imports outside the Target's observed files.
    """
    if targeted and current:
        untouched = {name: records for name, records in previous.items() if name not in current}
        current.update(retain_owners(untouched, {"discovery", "worker-discovery"}))
    for name, records in retain_owners(previous, keep).items():
        current.setdefault(name, []).extend(records)
