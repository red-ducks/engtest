"""
Exercise worker checkpoint recovery and rejection at the coverage artifact boundary.
"""

import runpy
import shutil
import unittest
from pathlib import Path

from engtest.coverage_artifact import RunCoverage
from engtest.discovery import discover
from engtest.execution import run_tests
from engtest.line_coverage import LineCollector
from engtest.worker_coverage import WorkerShards
from integration.cli_support import temporary_project

FIXTURE = Path(__file__).parent / "cli/data/coverage"


class WorkerCheckpointTests(unittest.TestCase):
    def test_deleted_source_does_not_poison_later_checkpoints(self):
        """
        Keep readable sources and allow a worker to export its next assignment.
        """
        with temporary_project() as root:
            source = root / "test_thread.py"
            shutil.copy(FIXTURE / "test_thread.py.txt", source)
            transient = root / "generated.py"
            shutil.copy(FIXTURE / "subject.py", transient)
            collector = LineCollector(root, None)
            with collector.collect("worker-discovery"):
                selection = discover(root)
                runpy.run_path(str(transient))
                transient.unlink()
                first = collector.result(1, [], "worker-1", drain=True)
                run_tests(selection.tests, None, collector.case)
                second = collector.result(1, selection.tests, "worker-1", drain=True)
            self.assertIn("generated.py", first.partial_reason or "")
            self.assertIn(source.name, first.shards[0]["files"])
            self.assertIsNone(second.unavailable)
            self.assertIsNone(second.partial_reason)

    def test_missing_and_misattributed_checkpoints_are_partial(self):
        """
        Reject missing checkpoints and case hits that omit the assigned source.
        """
        with temporary_project() as root:
            shutil.copy(FIXTURE / "test_thread.py.txt", root / "test_thread.py")
            (test,) = discover(root).tests
            part = RunCoverage(
                [str(root)],
                1,
                [
                    {
                        "id": "worker-1",
                        "files": {
                            "helper.py": {
                                "sha256_at_export": "a" * 64,
                                "contexts": {"case:" + test.id: [1]},
                                "observed_arcs": {"case:" + test.id: [(-1, 1)]},
                                "possible_branches": [],
                                "observed_branches": {"case:" + test.id: []},
                            }
                        },
                    }
                ],
            )
            invalid = RunCoverage([str(root)], 1, [{"id": "worker-2", "files": {}}])
            for checkpoint in (None, invalid, part):
                run = RunCoverage([str(root)], 2)
                WorkerShards(run).accept(1, test, checkpoint)
                self.assertTrue(run.partial_reason)

    def test_line_only_checkpoint_retains_hits_and_marks_coverage_partial(self):
        """
        Preserve valid line hits when a worker supplies no usable branch data.
        """
        with temporary_project() as root:
            source = root / "test_thread.py"
            shutil.copy(FIXTURE / "test_thread.py.txt", source)
            (test,) = discover(root).tests
            owner = "case:" + test.id
            part = RunCoverage(
                [str(root)],
                1,
                [
                    {
                        "id": "worker-1",
                        "files": {
                            source.name: {
                                "sha256_at_export": "a" * 64,
                                "contexts": {"worker-discovery": [1], owner: [12]},
                                "observed_arcs": {},
                                "possible_branches": None,
                                "observed_branches": {},
                            }
                        },
                    }
                ],
            )
            run = RunCoverage([str(root)], 2)
            WorkerShards(run).accept(1, test, part)
            self.assertEqual(
                run.partial_reason, f"incomplete branches for {source.name}"
            )
            file = run.shards[0]["files"][source.name]
            self.assertIsNone(file["possible_branches"])
            self.assertEqual(file["contexts"][owner], [12])
