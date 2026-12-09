"""
Inspect line attribution from the installed engtest command.
"""

import json
import shutil
from pathlib import Path

from integration.cli_support import read_run, run_engtest, temporary_project

FIXTURE = Path(__file__).parent / "data" / "coverage"


def test_serial_row_ownership():
    """
    Attribute shared and distinct lines to exact rows across failure and cleanup.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_rows.py.txt", root / "test_rows.py")
        shutil.copy(FIXTURE / "subject.py", root)
        result = run_engtest(root, "-n", "0", "--seed", "1")
        assert result.returncode == 1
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


def test_automatic_single_case_collects_on_the_runner_thread():
    """
    Resolve automatic workers to serial and omit background thread execution.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_thread.py.txt", root / "test_thread.py")
        result = run_engtest(root)
        assert result.returncode == 0
        run = read_run(root)
        assert run["workers"] == "auto"
        assert run["coverage"] == {
            "workers": 1,
            "status": "complete",
            "path": "coverage.json",
        }
        artifact = json.loads(
            next(root.glob(".engtest/runs/*/coverage.json")).read_text()
        )
        file = artifact["shards"][0]["files"]["test_thread.py"]
        assert 12 in file["contexts"]["case:test_thread.py::test_thread"]
        assert all(5 not in lines for lines in file["contexts"].values())


def test_worker_rediscovery_error_retains_discovery_hits():
    """
    Keep worker rediscovery observations despite missing test results.
    """
    with temporary_project() as root:
        fixture = FIXTURE.parent / "worker-discovery"
        shutil.copy(fixture / "test_worker.py.txt", root / "test_worker.py")
        result = run_engtest(root, "-n", "2")
        assert result.returncode == 2
        assert "worker cannot load this file" in result.stderr
        info = read_run(root)["coverage"]
        assert info["workers"] == 2 and info["status"] == "partial"
        artifact = next(root.glob(".engtest/runs/*/coverage.json"))
        parent, *workers = json.loads(artifact.read_text())["shards"]
        assert "discovery" in parent["files"]["test_worker.py"]["contexts"]
        assert any(
            4 in w["files"]["test_worker.py"]["contexts"]["worker-discovery"]
            for w in workers
        )


def test_lost_tracer_reports_uncollected():
    """
    Preserve a passing result while explicitly rejecting untrustworthy data.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_trace.py.txt", root / "test_trace.py")
        result = run_engtest(root)
        assert result.returncode == 0
        info = read_run(root)["coverage"]
        assert info["status"] == "uncollected" and "path" not in info
        assert info["reason"] in result.stderr


def test_discovery_error_retains_partial_coverage():
    """
    Keep discovery observations and a completed case when import fails.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_thread.py.txt", root / "test_thread.py")
        shutil.copy(FIXTURE / "test_bad.py.txt", root / "test_bad.py")
        result = run_engtest(root)
        assert result.returncode == 2
        info = read_run(root)["coverage"]
        assert info["status"] == "partial"
        artifact = json.loads(
            next(root.glob(".engtest/runs/*/coverage.json")).read_text()
        )
        assert artifact["shards"][0]["files"]["test_bad.py"]["contexts"] == {
            "discovery": [1]
        }


def test_displaced_collector_keeps_failed_result():
    """
    Report a test failure when the test leaves another collector active.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_nested.py.txt", root / "test_nested.py")
        result = run_engtest(root)
        assert result.returncode == 1
        run = read_run(root)
        assert run["tests"][0]["status"] == "failed"
        assert run["coverage"]["status"] == "uncollected"
        assert run["coverage"]["reason"] in result.stderr


def test_symlinked_test_records_its_source_scope():
    """
    Include the resolved file target and flag missing externally linked source.
    """
    with temporary_project() as root, temporary_project() as external:
        source = external / "suite.py"
        shutil.copy(FIXTURE / "test_thread.py.txt", source)
        link = root / "test_link.py"
        try:
            link.symlink_to(source)
        except (NotImplementedError, OSError):
            return  # Some platforms require privileges to create symbolic links.
        assert run_engtest(root, link.name).returncode == 0
        run = read_run(root)
        assert run["coverage"]["status"] == "complete"
        artifact = next(root.glob(".engtest/runs/*/coverage.json"))
        files = json.loads(artifact.read_text())["shards"][0]["files"]
        assert "case:test_link.py::test_thread" in files[source.as_posix()]["contexts"]
        with temporary_project() as other:
            (other / link.name).symlink_to(source)
            assert run_engtest(other).returncode == 0
            info = read_run(other)["coverage"]
            assert info["status"] == "partial" and "test_link.py" in info["reason"]


def test_parallel_row_ownership():
    """
    Observe separate discovery and shared and distinct lines in two real workers.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_workers.py.txt", root / "test_workers.py")
        shutil.copy(FIXTURE / "subject.py", root)
        assert run_engtest(root, "-n", "2", "--seed", "1").returncode == 0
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


def test_worker_loss_preserves_returned_case():
    """
    Retain a completed sibling's result and hits after a worker exits abruptly.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_worker_loss.py.txt", root / "test_loss.py")
        shutil.copy(FIXTURE / "subject.py", root)
        result = run_engtest(root, "-n", "2", "--seed", "5")
        assert result.returncode == 2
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
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_changed.py.txt", root / "test_changed.py")
        shutil.copy(FIXTURE / "subject.py", root)
        assert run_engtest(root, "-n", "2").returncode == 0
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


def test_serial_distinguishes_a_covered_line_from_a_missed_exit():
    """
    Keep existing line ownership and mark an untaken function exit separately.
    """
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_branch.py.txt", root / "test_λ[1].py")
        assert run_engtest(root, "-n", "0").returncode == 0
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
    with temporary_project() as root:
        shutil.copy(FIXTURE / "test_generator_resume.py.txt", root / "test_resume.py")
        assert run_engtest(root, "-n", "0", "--seed", "0").returncode == 0
        artifact = next(root.glob(".engtest/runs/*/coverage.json"))
        file = json.loads(artifact.read_text())["shards"][0]["files"]["test_resume.py"]
        first = "case:test_resume.py::test_first"
        second = "case:test_resume.py::test_second"
        assert file["contexts"][first] == [2, 10]
        assert file["contexts"][second] == [3, 14]
        assert [2, 3] in file["observed_arcs"][second]
