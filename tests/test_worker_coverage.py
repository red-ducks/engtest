"""
Check which worker observations can contribute to complete coverage.
"""

from engtest import param
from engtest.coverage_artifact import Arc, CoverageShard, FileCoverage, RunCoverage
from engtest.worker_coverage import WorkerShards

# --- Helpers ---


def _empty_module() -> FileCoverage:
    """
    Model a worker importing an empty package during discovery.
    """
    return FileCoverage(
        sha256_at_export="a" * 64,
        contexts={},
        observed_arcs={"worker-discovery": [(-1, 0), (0, -1)]},
        possible_branches=[],
        observed_branches={"worker-discovery": []},
    )


def _accept(file: FileCoverage) -> RunCoverage:
    """
    Submit one worker's observations to a parallel run.
    """
    run = RunCoverage(["."], workers=2)
    shard = CoverageShard(id="worker-1", files={"pkg/__init__.py": file})
    part = RunCoverage(run.roots, workers=1, shards=[shard])
    WorkerShards(run).accept(1, None, part)
    return run


# --- Tests ---


def test_empty_module_retains_raw_arcs_without_line_or_branch_credit() -> None:
    """
    Keep both frame markers and their owner when the module has no executable lines.
    """
    run = _accept(_empty_module())

    assert run.partial_reason is None
    assert run.shards[0]["files"]["pkg/__init__.py"] == _empty_module()


# --- Failures ---


@param((0, 1))
@param((-2, 0))
@param((0, 0))
@param((-1, False))
def test_only_empty_module_markers_can_contain_zero(arc: Arc) -> None:
    """
    Reject other zero endpoints and booleans that compare equal to zero.
    """
    file = _empty_module()
    file["observed_arcs"]["worker-discovery"].append(arc)

    run = _accept(file)

    assert run.partial_reason
    assert not run.shards


def test_line_zero_cannot_count_as_executed() -> None:
    """
    A valid frame marker does not make zero a valid line number.
    """
    file = _empty_module()
    file["contexts"]["worker-discovery"] = [0]

    run = _accept(file)

    assert run.partial_reason
    assert not run.shards


def test_empty_module_markers_are_not_possible_branches() -> None:
    """
    Reject an entry marker in the static branch list.
    """
    file = _empty_module()
    file["possible_branches"] = [(-1, 0)]

    run = _accept(file)

    assert run.partial_reason
    assert not run.shards


def test_empty_module_markers_are_not_observed_branches() -> None:
    """
    Reject an exit marker in a worker's attributed branch observations.
    """
    file = _empty_module()
    file["observed_branches"]["worker-discovery"] = [(0, -1)]

    run = _accept(file)

    assert run.partial_reason == "worker-1: invalid observed_branches for pkg/__init__.py"
    assert not run.shards
