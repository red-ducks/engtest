"""
Build and store coverage evidence from a successful full run.
"""

import dataclasses
import fnmatch
import hashlib
import importlib.metadata
import json
import os
import pathlib
import sys
import tempfile
from collections import defaultdict
from typing import TYPE_CHECKING, NotRequired, TypedDict, TypeGuard

from engtest.coverage_artifact import FileCoverage, RunCoverage, source_label
from engtest.discovery import TEST_FILE_PATTERN
from engtest.discovery_signature import DiscoverySignature, discovery_signature
from engtest.git_snapshot import GitSnapshot, read_snapshot_bytes

if TYPE_CHECKING:
    from engtest.configuration import WorkerCount
    from engtest.discovery import TestCase
    from engtest.execution import TestResult


@dataclasses.dataclass(frozen=True)
class ProjectState:
    """
    Project files and execution environment captured before Discovery.
    """

    root: pathlib.Path
    files: GitSnapshot
    environment: str


class Baseline(TypedDict):
    version: int
    environment: str
    files: GitSnapshot
    cases: dict[str, list[str]]
    discovery: dict[str, DiscoverySignature]
    testdata: NotRequired[str | None]


# Older baselines did not check for unobserved launches across the entire CLI case.
BASELINE_VERSION = 2


def environment_signature(workers: "WorkerCount | None") -> str:
    """
    Fingerprint the interpreter, imports, and process settings without storing secrets.

    Codex supplies a new tool-call ID for each command.
    """
    packages = sorted((dist.name or "", dist.version) for dist in importlib.metadata.distributions())
    settings = {
        "python": [sys.version, sys.executable, sys.platform, sys.path],
        "packages": packages,
        "workers": workers if workers is not None else "auto",
        "environment": {name: value for name, value in os.environ.items() if name != "CODEX_TOOL_CALL_ID"},
    }
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()


def build_baseline(
    project: ProjectState,
    cases: list["TestCase"],
    results: list["TestResult"],
    coverage: RunCoverage,
    *,
    previous: Baseline | None = None,
) -> Baseline | None:
    """
    Build evidence from fresh results and any verified skipped cases.
    """
    files = project.files
    expected = {case.id for case in cases}
    executed = {result.id for result in results}
    unavailable = coverage.unavailable or coverage.partial_reason or not coverage.shards
    if unavailable or not expected:
        return None
    if previous is None and executed != expected:
        return None
    if len(executed) != len(results) or not executed <= expected or any(result.failure for result in results):
        return None

    observations = _coverage_observations(files, coverage)
    if observations is None:
        return None
    hits, discovery = observations

    case_paths, test_paths = _case_dependencies(project, cases, results, hits, previous)
    observed = set(discovery).union(*hits.values())
    signatures = _discovery_signatures(project.root, files, observed, discovery, test_paths)
    if signatures is None:
        return None
    _retain_signatures(signatures, files, previous)

    return {
        "version": BASELINE_VERSION,
        "environment": project.environment,
        "files": files,
        "cases": case_paths,
        "discovery": signatures,
        "testdata": coverage.initial_testdata,
    }


def _retain_signatures(
    signatures: dict[str, DiscoverySignature], files: GitSnapshot, previous: Baseline | None
) -> None:
    """
    Carry over unchanged Discovery evidence when a partial run has no replacement.
    """
    if previous is None:
        return
    for path, signature in previous["discovery"].items():
        if files.get(path) == previous["files"][path]:
            signatures.setdefault(path, signature)


def testdata_signature(root: pathlib.Path, files: GitSnapshot | None) -> str | None:
    """
    Include empty directories that can generate glob rows and reject ignored data.
    """
    if files is None:
        return None
    locations = _testdata_locations(root, files)
    entries: list[str] = []
    try:
        for location in locations:
            if location.is_symlink():
                return None
            if location.is_dir():
                _record_entries(root, location, entries, files)
    except (OSError, RecursionError, ValueError):
        return None
    return hashlib.sha256(json.dumps(sorted(entries)).encode()).hexdigest()


def _testdata_locations(root: pathlib.Path, files: GitSnapshot) -> set[pathlib.Path]:
    """
    Find local and shared Test Data directories for the project's Test Files.
    """
    locations = set()
    for name in files:
        path = root / name
        if not fnmatch.fnmatchcase(path.name, TEST_FILE_PATTERN):
            continue
        locations.add(path.parent / "testdata")
        shared = next((parent for parent in path.parents if parent.name == "tests"), None)
        if shared is not None:
            locations.add(shared / "testdata")
    return locations


def _record_entries(root: pathlib.Path, directory: pathlib.Path, entries: list[str], files: GitSnapshot) -> None:
    """
    Require every regular Test Data input to have a verified Git digest.
    """
    entries.append(directory.relative_to(root).as_posix())
    for path in directory.iterdir():
        if path.is_symlink():
            raise OSError("linked Test Data")
        if path.is_dir():
            _record_entries(root, path, entries, files)
            continue
        name = path.relative_to(root).as_posix()
        if name not in files or not files[name]["digest"]:
            raise OSError("unverified Test Data")


def _coverage_observations(
    files: GitSnapshot, coverage: RunCoverage
) -> tuple[dict[str, set[str]], dict[str, set[int]]] | None:
    """
    Group coverage by Test Case and Discovery after verifying source digests.
    """
    hits: dict[str, set[str]] = defaultdict(set)
    discovery: dict[str, set[int]] = defaultdict(set)
    for shard in coverage.shards:
        for path, file in shard["files"].items():
            if path in files and files[path]["digest"] != file["sha256_at_export"]:
                return None
            _record_observations(path, file, hits, discovery)
    return hits, discovery


def _record_observations(
    path: str, file: FileCoverage, hits: dict[str, set[str]], discovery: dict[str, set[int]]
) -> None:
    """
    Count arc-only observations as dependencies even without line hits.
    """
    for owner in file["observed_arcs"].keys() | file["contexts"].keys():
        if owner.startswith("case:"):
            hits[owner.removeprefix("case:")].add(path)
        elif owner in {"discovery", "worker-discovery"}:
            discovery[path].update(file["contexts"].get(owner, ()))


def _case_dependencies(
    project: ProjectState,
    cases: list["TestCase"],
    results: list["TestResult"],
    hits: dict[str, set[str]],
    previous: Baseline | None,
) -> tuple[dict[str, list[str]], set[str]]:
    """
    Record project-visible source and data dependencies for eligible Test Cases.
    """
    case_paths: dict[str, list[str]] = {}
    test_paths = set()
    results_by_id = {result.id: result for result in results}
    for case in cases:
        assert case.path is not None
        own = source_label(project.root, case.path.resolve())
        test_paths.add(own)
        result = results_by_id.get(case.id)
        if result is None:
            paths = previous["cases"].get(case.id) if previous is not None else None
        else:
            paths = _verified_dependencies(project, own, hits[case.id], result)
        if paths is not None:
            case_paths[case.id] = paths
    return case_paths, test_paths


def _verified_dependencies(project: ProjectState, own: str, hits: set[str], result: "TestResult") -> list[str] | None:
    """
    An ignored or external dependency makes its case uncertain.
    """
    # Parent coverage cannot prove what a command read or executed.
    if result.unobserved_subprocess:
        return None
    paths = hits | {source_label(project.root, pathlib.Path(path)) for path in result.data_files}
    files = project.files
    if own in hits and all(path in files and files[path]["digest"] for path in paths):
        return sorted(paths)
    return None


def _discovery_signatures(
    root: pathlib.Path,
    files: GitSnapshot,
    observed: set[str],
    discovery: dict[str, set[int]],
    test_paths: set[str],
) -> dict[str, DiscoverySignature] | None:
    """
    Save Discovery signatures only for source matching the Git snapshot.
    """
    signatures = {}
    for path in observed:
        if path not in files or not files[path]["digest"]:
            continue
        source = read_snapshot_bytes(root / path, files[path]["digest"])
        if source is None:
            return None
        try:
            signatures[path] = discovery_signature(source, discovery.get(path), test_file=path in test_paths)
        except (OSError, SyntaxError, ValueError, RecursionError):
            return None
    return signatures


def load_baseline(root: pathlib.Path) -> Baseline:
    """
    Read a compatible baseline or raise an error that explains a full fallback.
    """
    try:
        payload = json.loads(_path(root).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError("no full-run baseline") from exc
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError("unreadable full-run baseline") from exc
    if not valid_baseline(payload):
        raise ValueError("invalid or incompatible full-run baseline")
    return payload


def save_baseline(root: pathlib.Path, baseline: Baseline | None) -> None:
    """
    Atomically publish full-run evidence, or discard it after an unusable full run.
    """
    path = _path(root)
    if baseline is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temporary = pathlib.Path(directory) / path.name
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(baseline, file, sort_keys=True)
        temporary.replace(path)


def _path(root: pathlib.Path) -> pathlib.Path:
    """
    Locate the persisted full-run selection baseline beneath the project root.
    """
    return root / ".engtest" / "selection-baseline.json"


def valid_baseline(data: object) -> TypeGuard[Baseline]:
    """
    Validate the saved baseline version, record shapes, and file references.
    """
    if not isinstance(data, dict) or data.get("version") != BASELINE_VERSION:
        return False
    files, cases, discovery = (data.get(key) for key in ("files", "cases", "discovery"))
    return (
        isinstance(data.get("environment"), str)
        and isinstance(data.get("testdata"), str | None)
        and isinstance(files, dict)
        and isinstance(cases, dict)
        and isinstance(discovery, dict)
        and all(_valid_state(state) for state in files.values())
        and all(_strings(paths) and all(path in files for path in paths) for paths in cases.values())
        and all(
            path in files
            and isinstance(signature, dict)
            and isinstance(signature.get("digest"), str)
            and _strings(signature.get("cold_functions"))
            and "observed_tests" in signature
            and (signature["observed_tests"] is None or _strings(signature["observed_tests"]))
            for path, signature in discovery.items()
        )
    )


def _valid_state(state: object) -> bool:
    """
    Check the saved Git state for a single project file.
    """
    return (
        isinstance(state, dict)
        and {"digest", "index", "executable"} <= state.keys()
        and isinstance(state["digest"], str | None)
        and isinstance(state["index"], str | None)
        and type(state["executable"]) is bool
    )


def _strings(value: object) -> bool:
    """
    Recognize a decoded JSON list whose items are all strings.
    """
    return isinstance(value, list) and all(isinstance(item, str) for item in value)
