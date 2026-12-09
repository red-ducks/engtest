"""
Exercise a serial coverage shard without installing it into the CLI lifecycle.
"""

import hashlib
import json
import shutil
import unittest
from pathlib import Path

from engtest.discovery import discover
from engtest.execution import run_tests
from engtest.line_coverage import SerialCollector
from integration.cli_support import temporary_project


class SerialCollectorTests(unittest.TestCase):
    def test_exports_observed_source_identity_and_literal_case_id(self):
        """
        Expose a portable JSON shard with the source digest and exact Test ID.
        """
        with temporary_project() as root:
            source = root / "test_λ[1].py"
            fixture = Path(__file__).parent / "cli/data/coverage/test_thread.py.txt"
            shutil.copy(fixture, source)
            collector = SerialCollector(root, None)
            with collector.collect():
                selection = discover(root)
                collector.switch("runner")
                run_tests(selection.tests, None, collector.case)
            result = collector.result(1, selection.tests)
            self.assertIsNone(result.unavailable)
            self.assertIsNone(result.partial_reason)
            shard = json.loads(json.dumps(result.shards[0]))
            file = shard["files"][source.name]
            self.assertEqual(
                file["sha256_at_export"],
                hashlib.sha256(source.read_bytes()).hexdigest(),
            )
            self.assertIn("case:test_λ[1].py::test_thread", file["contexts"])
