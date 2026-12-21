"""
Define the portable coverage observations used by the runner and diagnostics.
"""

import dataclasses
import pathlib
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from engtest.discovery import TestCase


Arc = tuple[int, int]


class FileCoverage(TypedDict):
    sha256_at_export: str
    contexts: dict[str, list[int]]
    observed_arcs: dict[str, list[Arc]]
    possible_branches: list[Arc] | None
    observed_branches: dict[str, list[Arc]]


class CoverageShard(TypedDict):
    id: str
    files: dict[str, FileCoverage]


@dataclasses.dataclass
class RunCoverage:
    roots: list[str]
    workers: int
    shards: list[CoverageShard] = dataclasses.field(default_factory=list)
    unavailable: str | None = None
    partial_reason: str | None = None
    initial_digests: dict[str, str | None] = dataclasses.field(default_factory=dict)
    initial_testdata: str | None = None


def observed_lines(files: list[FileCoverage]) -> set[int]:
    """
    Combine lines across workers and contexts for one source file.
    """
    contexts = (hits for file in files for hits in file["contexts"].values())
    return {line for hits in contexts for line in hits}


def has_branch_attribution(
    contexts: dict[str, list[int]],
    raw: dict[str, list[Arc]],
    attributed: dict[str, list[Arc]],
) -> bool:
    """
    Check that every line owner has raw arcs and each raw owner has attribution.
    """
    return contexts.keys() <= raw.keys() == attributed.keys() and all(raw.values())


def branch_artifact(coverage: RunCoverage) -> dict[str, object]:
    """
    Build the versioned coverage.json payload from engtest observations.
    """
    return {
        "schema_version": 2,
        "mode": "branches",
        "run": "run.json",
        "scope": "process-main-thread",
        "roots": coverage.roots,
        "shards": coverage.shards,
    }


def source_label(root: pathlib.Path, path: pathlib.Path) -> str:
    """
    Use project-relative labels for local sources and absolute labels elsewhere.
    """
    return (path.relative_to(root) if path.is_relative_to(root) else path).as_posix()


def missing_case_source(
    root: pathlib.Path,
    test: "TestCase",
    files: dict[str, FileCoverage],
    *,
    prior_worker_files: dict[str, FileCoverage] | None = None,
) -> str | None:
    """
    Explain missing Test Case coverage or missing first-import coverage in a worker.
    """
    assert test.path is not None
    name = source_label(root, test.path.resolve())
    file = files.get(name)
    if file is None or "case:" + test.id not in file["contexts"]:
        return f"Test Case source was not observed: {test.id}"
    if prior_worker_files is not None and name not in prior_worker_files and "worker-discovery" not in file["contexts"]:
        return f"Worker discovery was not observed: {name}"
    return None
