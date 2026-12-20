"""
Check branch attribution for successive snapshots within a run.
"""

import hashlib
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import coverage

from engtest.coverage_artifact import Arc, FileCoverage
from engtest.coverage_branches import BRANCH_REUSE_SUPPORTED, BranchAnalyzer, analyze_branches

SOURCE = b"""def choose(value):
    if (
        value
    ):
        return True
"""


# --- Helpers ---


def _file(source: bytes, raw: dict[str, list[Arc]]) -> FileCoverage:
    """
    Prepare one export with the source digest and its physical transitions.
    """
    return FileCoverage(
        sha256_at_export=hashlib.sha256(source).hexdigest(),
        contexts={},
        observed_arcs=raw,
        possible_branches=None,
        observed_branches={},
    )


# --- Tests ---


def test_repeated_exports_keep_branch_exits_separate() -> None:
    """
    Normalize a multiline condition separately for each owner and each worker export.
    """
    analyzer = BranchAnalyzer()
    first = _file(SOURCE, {"case:a[0]": [(3, 5)], "case:a[1]": [(3, -1)], "runner": [(1, -1)]})
    second = _file(SOURCE, {"runner": [(3, 5)]})
    sources = {"choose.py": SOURCE}
    first_error = analyzer.analyze(sources, {"choose.py": first})

    second_error = analyzer.analyze(sources, {"choose.py": second})

    assert first_error is second_error is None
    assert first["possible_branches"] == second["possible_branches"] == [(2, -1), (2, 5)]
    assert first["observed_branches"] == {"case:a[0]": [(2, 5)], "case:a[1]": [(2, -1)], "runner": []}
    assert second["observed_branches"] == {"runner": [(2, 5)]}


def test_changed_source_can_lose_branch_exits() -> None:
    """
    Reanalyze the new bytes when a previously branching file becomes straight-line code.
    """
    analyzer = BranchAnalyzer()
    first = _file(SOURCE, {"runner": [(3, 5)]})
    changed = b"def choose(value):\n    return value\n"
    second = _file(changed, {"runner": [(2, -1)]})
    first_error = analyzer.analyze({"choose.py": SOURCE}, {"choose.py": first})

    second_error = analyzer.analyze({"choose.py": changed}, {"choose.py": second})

    assert first_error is second_error is None
    assert first["possible_branches"] == [(2, -1), (2, 5)]
    assert second["possible_branches"] == []
    assert second["observed_branches"] == {"runner": []}


def test_incompatible_coverage_engine_retains_attribution() -> None:
    """
    Retain the public report's exits when the internal analysis signature changes.
    """
    analyzer = BranchAnalyzer()
    sources = {"choose.py": SOURCE}
    raw = {"case:λ[1]": [(3, -1)]}
    expected = _file(SOURCE, raw)
    actual = _file(SOURCE, raw)
    reference_error = analyze_branches(sources, {"choose.py": expected})

    with patch("coverage.results.analysis_from_file_reporter", side_effect=TypeError("signature changed"), create=True):
        error = analyzer.analyze(sources, {"choose.py": actual})

    assert reference_error is error is None
    assert actual == expected
    assert actual["observed_branches"] == {"case:λ[1]": [(2, -1)]}


def test_branch_analysis_matches_public_report() -> None:
    """
    Match Coverage.py on jumps out of a with block and pragma exclusions.
    """
    source = (Path(__file__).parent / "data" / "coverage" / "branches.py.txt").read_bytes()
    sources = {"choose.py": source}
    raw = {"case:take": [(3, 4), (9, 10)], "case:skip": [(3, 2), (2, 5)]}
    expected = _file(source, raw)
    actual = _file(source, raw)
    reference_error = analyze_branches(sources, {"choose.py": expected})

    error = BranchAnalyzer().analyze(sources, {"choose.py": actual})

    assert reference_error is error is None
    assert actual == expected
    assert actual["possible_branches"] == [(3, 4), (3, 5)]
    assert actual["observed_branches"] == {"case:take": [(3, 4)], "case:skip": [(3, 5)]}


def test_identical_worker_arcs_reuse_exits_across_owners() -> None:
    """
    Keep independent exits for a later owner even when fresh analysis is unavailable.
    """
    analyzer = BranchAnalyzer()
    sources = {"choose.py": SOURCE}
    first = _file(SOURCE, {"worker-discovery": [(3, 5)]})
    second = _file(SOURCE, {"case:a": [(3, 5)], "case:b": [(3, 5)]})
    first_error = analyzer.analyze(sources, {"choose.py": first})
    first["observed_branches"]["worker-discovery"].clear()

    unavailable = patch.object(coverage.CoverageData, "add_arcs", side_effect=OSError("unavailable"))
    with unavailable if BRANCH_REUSE_SUPPORTED else nullcontext():
        second_error = analyzer.analyze(sources, {"choose.py": second})

    assert first_error is second_error is None
    assert second["observed_branches"] == {"case:a": [(2, 5)], "case:b": [(2, 5)]}
    assert second["observed_branches"]["case:a"] is not second["observed_branches"]["case:b"]


def test_identical_worker_arcs_follow_the_exported_source() -> None:
    """
    Attribute the same physical transition to a moved condition after an edit.
    """
    analyzer = BranchAnalyzer()
    changed = b"def choose(value):\n\n    if value:\n\n        return True\n"
    first = _file(SOURCE, {"case:a": [(3, 5)]})
    second = _file(changed, {"case:a": [(3, 5)]})
    first_error = analyzer.analyze({"choose.py": SOURCE}, {"choose.py": first})

    second_error = analyzer.analyze({"choose.py": changed}, {"choose.py": second})

    assert first_error is second_error is None
    assert first["observed_branches"] == {"case:a": [(2, 5)]}
    assert second["observed_branches"] == {"case:a": [(3, 5)]}
