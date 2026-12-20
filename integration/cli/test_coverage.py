"""
Inspect line attribution from the installed engtest command.
"""

import errno
import json
import shutil
from collections.abc import Iterator
from pathlib import Path

from engtest import data
from integration.cli_support import read_run, run_engtest

FIXTURE = Path(__file__).parent / "data" / "coverage"


# --- Helpers ---


def _linked_paths() -> Iterator[tuple[Path, Path]]:
    """
    Yield a link and its external source only when the platform permits symlinks.
    """
    root = data.tempdir()
    external = data.tempdir()
    source = external / "suite.py"
    shutil.copy(FIXTURE / "test_thread.py.txt", source)
    link = root / "test_link.py"
    try:
        link.symlink_to(source)
    except (NotImplementedError, PermissionError):
        return
    except OSError as error:
        if error.errno not in {errno.ENOSYS, errno.ENOTSUP} and getattr(error, "winerror", None) != 1314:
            raise
        return
    yield link, source


# --- Tests ---


def test_automatic_single_case_collects_on_the_runner_thread():
    """
    Resolve automatic workers to serial and omit background thread execution.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_thread.py.txt", root / "test_thread.py")

    result = run_engtest(root)

    assert result.returncode == 0, result.stderr + result.stdout
    run = read_run(root)
    assert run["workers"] == "auto"
    assert run["coverage"] == {
        "workers": 1,
        "status": "complete",
        "path": "coverage.json",
    }
    artifact = json.loads(next(root.glob(".engtest/runs/*/coverage.json")).read_text())
    file = artifact["shards"][0]["files"]["test_thread.py"]
    assert 12 in file["contexts"]["case:test_thread.py::test_thread"]
    assert all(5 not in lines for lines in file["contexts"].values())


def test_symlinked_test_records_its_source_scope():
    """
    Include the resolved file target in coverage for an explicit symlink.
    """
    links = _linked_paths()

    for link, source in links:
        root = link.parent
        targeted = run_engtest(root, link.name)

        assert targeted.returncode == 0, targeted.stderr
        run = read_run(root)
        assert run["coverage"]["status"] == "complete"
        artifact = next(root.glob(".engtest/runs/*/coverage.json"))
        files = json.loads(artifact.read_text())["shards"][0]["files"]
        assert "case:test_link.py::test_thread" in files[source.as_posix()]["contexts"]


def test_parallel_row_ownership():
    """
    Observe separate discovery and shared and distinct lines in two real workers.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_workers.py.txt", root / "test_workers.py")
    shutil.copy(FIXTURE / "subject.py", root)

    result = run_engtest(root, "-n", "2", "--seed", "1")

    assert result.returncode == 0, result.stderr + result.stdout
    assert (root / "True").read_text() != (root / "False").read_text()
    info = read_run(root)["coverage"]
    assert info == {"status": "complete", "workers": 2, "path": "coverage.json"}
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    parent, *workers = json.loads(artifact.read_text())["shards"]
    assert parent["files"]["subject.py"]["contexts"]["discovery"]
    assert len(workers) == 2
    expected = {
        "worker-" + (root / "True").read_text(): ("test_choice[0]", 22),
        "worker-" + (root / "False").read_text(): ("test_choice[1]", 23),
    }
    for worker in workers:
        file = worker["files"]["subject.py"]
        contexts = file["contexts"]
        assert 3 in contexts["worker-discovery"]
        case, branch = expected.pop(worker["id"])
        assert {k: v for k, v in contexts.items() if k.startswith("case:")} == {
            "case:test_workers.py::" + case: [13, 14, 15, 17, 21, branch]
        }
        owner = "case:test_workers.py::" + case
        assert file["possible_branches"] == [[21, 22], [21, 23]]
        assert file["observed_branches"][owner] == [[21, branch]]
        assert file["observed_branches"]["worker-discovery"] == []
        assert [21, branch] in file["observed_arcs"][owner]
    assert not expected


def test_serial_distinguishes_a_covered_line_from_a_missed_exit():
    """
    Keep existing line ownership and mark an untaken function exit separately.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_branch.py.txt", root / "test_λ[1].py")

    result = run_engtest(root, "-n", "0")

    assert result.returncode == 0, result.stderr + result.stdout
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    coverage = json.loads(artifact.read_text())
    assert coverage["schema_version"] == 2
    file = coverage["shards"][0]["files"]["test_λ[1].py"]
    owner = "case:test_λ[1].py::test_choice[0]"
    # CPython 3.11 emits another line event on the multiline if header.
    assert file["contexts"][owner] in ([6, 8, 9, 14], [5, 6, 8, 9, 14])
    assert file["possible_branches"] == [[5, -4], [5, 8], [8, -4], [8, 9]]
    assert file["observed_branches"][owner] == [[5, 8], [8, 9]]
    assert [8, 9] in file["observed_arcs"][owner]


def test_resuming_a_generator_preserves_line_attribution():
    """
    Attribute a resume arc without crediting the previous row's yield line.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_generator_resume.py.txt", root / "test_resume.py")

    result = run_engtest(root, "-n", "0", "--seed", "0")

    assert result.returncode == 0, result.stderr + result.stdout
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    file = json.loads(artifact.read_text())["shards"][0]["files"]["test_resume.py"]
    first = "case:test_resume.py::test_first"
    second = "case:test_resume.py::test_second"
    assert file["contexts"][first] == [2, 10]
    assert file["contexts"][second] == [3, 14]
    assert [2, 3] in file["observed_arcs"][second]


# --- Failures ---


def test_serial_row_ownership():
    """
    Attribute shared and distinct lines to exact rows across failure and cleanup.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_rows.py.txt", root / "test_rows.py")
    shutil.copy(FIXTURE / "subject.py", root)

    result = run_engtest(root, "-n", "0", "--seed", "1")

    assert result.returncode == 1, result.stderr + result.stdout
    run = read_run(root)
    assert run["coverage"]["status"] == "partial"
    manifest = next(root.glob(".engtest/runs/*/run.json"))
    coverage = json.loads((manifest.parent / run["coverage"]["path"]).read_text())
    file = coverage["shards"][0]["files"]["subject.py"]
    contexts = file["contexts"]
    first = "case:test_rows.py::test_choice[0]"
    second = "case:test_rows.py::test_choice[1]"
    assert contexts[first] == [13, 14, 15, 17, 21, 22]
    assert contexts[second] == [13, 14, 15, 17, 21, 23]
    assert {owner for owner, lines in contexts.items() if 17 in lines} == {
        first,
        second,
    }
    assert 3 in contexts["discovery"]
    assert 8 in contexts["runner"]
    assert file["observed_branches"][first] == [[21, 22]]
    assert file["observed_branches"][second] == [[21, 23]]
    assert [8, -7] in file["observed_arcs"]["runner"]


def test_worker_rediscovery_error_retains_discovery_hits():
    """
    Keep worker rediscovery observations despite missing test results.
    """
    root = data.tempdir()
    fixture = FIXTURE.parent / "worker-discovery"
    shutil.copy(fixture / "test_worker.py.txt", root / "test_worker.py")

    result = run_engtest(root, "-n", "2")

    assert result.returncode == 2, result.stderr + result.stdout
    assert "worker cannot load this file" in result.stderr
    info = read_run(root)["coverage"]
    assert info["workers"] == 2 and info["status"] == "partial"
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    parent, *workers = json.loads(artifact.read_text())["shards"]
    assert "discovery" in parent["files"]["test_worker.py"]["contexts"]
    assert any(4 in w["files"]["test_worker.py"]["contexts"]["worker-discovery"] for w in workers)


def test_lost_tracer_reports_uncollected():
    """
    Preserve a passing result while explicitly rejecting untrustworthy data.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_trace.py.txt", root / "test_trace.py")

    result = run_engtest(root)

    assert result.returncode == 0, result.stderr + result.stdout
    info = read_run(root)["coverage"]
    assert info["status"] == "uncollected" and "path" not in info
    assert info["reason"] in result.stderr


def test_discovery_error_retains_partial_coverage():
    """
    Keep discovery observations and a completed case when import fails.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_thread.py.txt", root / "test_thread.py")
    shutil.copy(FIXTURE / "test_bad.py.txt", root / "test_bad.py")

    result = run_engtest(root)

    assert result.returncode == 2, result.stderr + result.stdout
    info = read_run(root)["coverage"]
    assert info["status"] == "partial"
    artifact = json.loads(next(root.glob(".engtest/runs/*/coverage.json")).read_text())
    assert artifact["shards"][0]["files"]["test_bad.py"]["contexts"] == {"discovery": [1]}


def test_displaced_collector_keeps_failed_result():
    """
    Report a test failure when the test leaves another collector active.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_nested.py.txt", root / "test_nested.py")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    run = read_run(root)
    assert run["tests"][0]["status"] == "failed"
    assert run["coverage"]["status"] == "uncollected"
    assert run["coverage"]["reason"] in result.stderr


def test_full_run_flags_missing_external_source() -> None:
    """
    Flag missing externally linked source during full discovery.
    """
    links = _linked_paths()

    for link, _ in links:
        root = link.parent
        full = run_engtest(root)

        assert full.returncode == 0, full.stderr
        info = read_run(root)["coverage"]
        assert info["status"] == "partial" and "test_link.py" in info["reason"]


def test_worker_loss_preserves_returned_case():
    """
    Retain a completed sibling's result and hits after a worker exits abruptly.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_worker_loss.py.txt", root / "test_loss.py")
    shutil.copy(FIXTURE / "subject.py", root)

    result = run_engtest(root, "-n", "2", "--seed", "5")

    assert result.returncode == 2, result.stderr + result.stdout
    assert "Parallel workers failed" in result.stderr
    run = read_run(root)
    assert run["coverage"]["status"] == "partial"
    case = "test_loss.py::test_a_return"
    assert run["tests"][0]["id"] == case
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    owner = "case:" + case
    shard = next(
        shard
        for shard in json.loads(artifact.read_text())["shards"]
        if owner in shard["files"]["test_loss.py"]["contexts"]
    )
    assert shard["files"]["test_loss.py"]["contexts"][owner] == [7]
    file = shard["files"]["subject.py"]
    assert file["possible_branches"] == [[21, 22], [21, 23]]
    assert file["observed_branches"][owner] == [[21, 22]]
    assert [21, 22] in file["observed_arcs"][owner]
    dead = "case:test_loss.py::test_b_crash"
    assert all(
        dead not in file["observed_arcs"]
        for shard in json.loads(artifact.read_text())["shards"]
        for file in shard["files"].values()
    )


def test_worker_incompatible_source():
    """
    Reject observations for a source whose digest differs from parent discovery.
    """
    root = data.tempdir()
    shutil.copy(FIXTURE / "test_changed.py.txt", root / "test_changed.py")
    shutil.copy(FIXTURE / "subject.py", root)

    result = run_engtest(root, "-n", "2")

    assert result.returncode == 0, result.stderr + result.stdout
    run = read_run(root)
    assert len(run["tests"]) == 2
    info = run["coverage"]
    assert info["status"] == "partial"
    assert "subject.py" in info["reason"]
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    parent, *workers = json.loads(artifact.read_text())["shards"]
    assert parent["files"]["subject.py"]["possible_branches"] == [
        [21, 22],
        [21, 23],
    ]
    case = "case:test_changed.py::test_change_source"
    assert any(case in w["files"]["test_changed.py"]["contexts"] for w in workers)
    assert all(
        case not in w["files"].get("subject.py", {}).get(field, {})
        for w in workers
        for field in ("contexts", "observed_arcs", "observed_branches")
    )
