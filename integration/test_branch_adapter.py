"""
Exercise the branch adapter and artifact independently of CLI collection.
"""

import hashlib
import json
import runpy
import shutil
import unittest
from pathlib import Path

from coverage import Coverage

from engtest.coverage_artifact import FileCoverage, RunCoverage, branch_artifact
from engtest.coverage_branches import analyze_branches
from integration.cli_support import temporary_project

FIXTURE = Path(__file__).parent / "cli/data/coverage/test_branch.py.txt"


class BranchAdapterTests(unittest.TestCase):
    def test_reports_the_snapshot_and_literal_context(self):
        """
        Serialize a taken multiline branch and a possible function exit.
        """
        with temporary_project() as root:
            path = root.resolve() / "test_λ[1].py"
            shutil.copy(FIXTURE, path)
            choose = runpy.run_path(str(path))["choose"]
            owner = "case:test_λ[1].py::test_choice[0]"
            coverage = Coverage(data_file=None, config_file=False, branch=True)
            coverage.set_option("run:core", "ctrace")
            with coverage.collect():
                coverage.switch_context(owner)
                self.assertTrue(choose(True))
            data = coverage.get_data()
            data.set_query_context(owner)
            source = path.read_bytes()
            file = FileCoverage(
                sha256_at_export=hashlib.sha256(source).hexdigest(),
                contexts={owner: [6, 8, 9]},
                observed_arcs={owner: sorted(data.arcs(str(path)) or ())},
                possible_branches=None,
                observed_branches={},
            )
            self.assertIsNone(analyze_branches({path.name: source}, {path.name: file}))
            run = RunCoverage(
                [str(root)], 1, [{"id": "serial", "files": {path.name: file}}]
            )
            artifact = json.loads(json.dumps(branch_artifact(run)))
            self.assertEqual(artifact["schema_version"], 2)
            record = artifact["shards"][0]["files"][path.name]
            self.assertEqual(record["contexts"], {owner: [6, 8, 9]})
            self.assertEqual(
                record["possible_branches"], [[5, -4], [5, 8], [8, -4], [8, 9]]
            )
            self.assertEqual(record["observed_branches"], {owner: [[5, 8], [8, 9]]})
