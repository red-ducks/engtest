"""
Exercise the installed CLI independently of engtest's own discovery.
"""

import os
import pathlib
import sys
import unittest

from integration.cli_support import executed_ids, run_engtest, temporary_project, write


class IndependentCliTests(unittest.TestCase):
    def test_installed_cli_discovers_tests_and_propagates_outcomes(self) -> None:
        with temporary_project() as root:
            write(
                root,
                "test_example.py",
                """from pathlib import Path

def test_passing():
    Path("ran").touch()

def test_failing():
    assert False, "deliberate smoke failure"
""",
            )

            passed = run_engtest(root, "test_example.py::test_passing")
            self.assertEqual(passed.returncode, 0, passed.stderr + passed.stdout)
            self.assertTrue((root / "ran").is_file())

            failed = run_engtest(root)
            self.assertEqual(failed.returncode, 1, failed.stderr + failed.stdout)
            self.assertIn("deliberate smoke failure", failed.stdout)

            missing = run_engtest(root, "test_example.py::test_missing")
            self.assertEqual(missing.returncode, 5, missing.stderr + missing.stdout)

    @unittest.skipIf(sys.version_info < (3, 14), "requires deferred annotations")
    def test_parameter_binding_does_not_evaluate_annotations(self) -> None:
        """
        A type available only to a type checker does not prevent collection.
        """
        with temporary_project() as root:
            write(
                root,
                "test_math.py",
                """from typing import TYPE_CHECKING

from engtest import param

if TYPE_CHECKING:
    from decimal import Decimal

@param(42)
def test_value(value: Decimal):
    assert value == 42
""",
            )

            result = run_engtest(root)

            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual(executed_ids(root), ["test_math.py::test_value[0]"])

    @unittest.skipUnless(os.name == "posix", "requires POSIX parent path resolution")
    def test_missing_directory_cannot_select_its_parent(self) -> None:
        """
        An invalid path ending in ".." cannot select the current directory.
        """
        with temporary_project() as root:
            write(root, "test_math.py", "def test_addition():\n    assert 1 + 2 == 3\n")
            target = str(pathlib.Path("missing_directory") / "..")

            result = run_engtest(root, target)

            self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
            self.assertIn(f"ERROR {target}:", result.stderr)
