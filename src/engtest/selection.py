"""
Select Test Cases using positive dependencies from a full run.
"""

import dataclasses
import hashlib
import pathlib
from typing import Literal

from engtest.coverage_artifact import source_label
from engtest.discovery import TestCase
from engtest.discovery_signature import is_standalone_test_file, matches_discovery
from engtest.git_snapshot import GitSnapshot
from engtest.selection_baseline import Baseline


@dataclasses.dataclass(frozen=True)
class Selection:
    """
    Machine-readable scope and explanations for a run.
    """

    mode: Literal["full", "selected", "target"]
    reason: str
    included: dict[str, str] = dataclasses.field(default_factory=dict)
    skipped: int = 0


def select(
    root: pathlib.Path,
    files: GitSnapshot,
    baseline: Baseline,
    environment: str,
    cases: list[TestCase],
) -> Selection:
    """
    Include cases with changed dependencies or insufficient individual evidence.
    """
    if environment != baseline["environment"]:
        return Selection("full", "the execution environment changed")
    changed = {
        path
        for path in files.keys() | baseline["files"].keys()
        if files.get(path) != baseline["files"].get(path)
    }
    case_paths = {
        case.id: source_label(root, case.path.resolve())
        for case in cases
        if case.path is not None
    }
    test_paths = set(case_paths.values())
    observed = test_paths | {
        path for paths in baseline["cases"].values() for path in paths
    }
    for path in sorted(changed):
        new_test_file = path in test_paths and path not in baseline["files"]
        if reason := _global_change(
            root, files, baseline, observed, path, new_test_file
        ):
            return Selection("full", reason)

    included = {}
    for case in cases:
        path = case_paths.get(case.id)
        prior = baseline["cases"].get(case.id)
        if path in changed:
            included[case.id] = f"changed Test File {path}"
        elif prior is None or path not in prior:
            included[case.id] = "no trustworthy coverage for this Test ID"
        elif hits := changed.intersection(prior):
            included[case.id] = f"observed changed file {min(hits)}"
    return Selection(
        "selected",
        "changed files and uncertain Test Cases",
        included,
        len(cases) - len(included),
    )


def _global_change(
    root: pathlib.Path,
    files: GitSnapshot,
    baseline: Baseline,
    observed: set[str],
    path: str,
    new_test_file: bool,
) -> str | None:
    """
    Explain when a changed path prevents safe affected-test selection.
    """
    if pathlib.PurePosixPath(path).suffix != ".py":
        return f"configuration or other input changed: {path}"
    if path not in observed:
        return f"no case-level evidence for changed source: {path}"
    signature = baseline["discovery"].get(path)
    if (not signature and not new_test_file) or pathlib.PurePosixPath(
        path
    ).name == "__init__.py":
        return f"import or discovery impact is uncertain: {path}"
    state = files.get(path)
    try:
        source = (root / path).read_bytes()
        if state is not None and hashlib.sha256(source).hexdigest() == state["digest"]:
            if new_test_file and is_standalone_test_file(source):
                return None
            if signature and matches_discovery(source, signature):
                return None
    except OSError:
        pass
    return f"import or discovery code changed: {path}"
