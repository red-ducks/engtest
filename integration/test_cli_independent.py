"""
Exercise the installed CLI independently of engtest's own discovery.
"""

import os
import pathlib
import sys
import unittest

from integration.cli_support import (
    executed_ids,
    read_run,
    run_engtest,
    temporary_project,
    write,
)


class IndependentCliTests(unittest.TestCase):
    def test_default_workers_run_rows_in_the_same_file_concurrently(self) -> None:
        if hasattr(os, "process_cpu_count"):
            cpus = os.process_cpu_count()
        elif hasattr(os, "sched_getaffinity"):
            cpus = len(os.sched_getaffinity(0))
        else:
            cpus = os.cpu_count()
        if (cpus or 1) < 2:
            self.skipTest("automatic parallel execution requires two available CPUs")

        with temporary_project() as root:
            write(
                root,
                "test_workers.py",
                """import os
import time
from pathlib import Path

from engtest import param

print("collection output")

@param(lambda: ("first", "second"))
@param(lambda: ("second", "first"))
def test_worker(names):
    name, other = names()
    Path(name).write_text(str(os.getpid()))
    deadline = time.monotonic() + 5
    while not Path(other).is_file():
        assert time.monotonic() < deadline, "parameter rows did not overlap"
        time.sleep(0.01)
    print(name)
    if name == "second":
        class WorkerFailure(Exception):
            pass
        raise WorkerFailure("deliberate worker failure")
""",
            )

            result = run_engtest(root, "test_workers.py::test_worker")

            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            self.assertIn("1 passed, 1 failed", result.stdout)
            self.assertIn("WorkerFailure: deliberate worker failure", result.stdout)
            self.assertEqual(result.stderr, "")
            self.assertNotIn("collection output", result.stdout)
            self.assertNotEqual(
                (root / "first").read_text(), (root / "second").read_text()
            )
            manifest = read_run(root)
            self.assertEqual(manifest["workers"], "auto")
            self.assertEqual(
                manifest["discovery_output"]["stdout"], "collection output\n"
            )
            passed = next(
                test for test in manifest["tests"] if test["status"] == "passed"
            )
            self.assertEqual(passed["stdout"], "first\n")

    def test_serial_workers_from_config_and_cli_override(self) -> None:
        for config, args in [(0, ()), (2, ("-n", "0"))]:
            with self.subTest(config=config, args=args), temporary_project() as root:
                write(
                    root,
                    "pyproject.toml",
                    "[tool.engtest]",
                    f"workers = {config}",
                    "random_order = false",
                )
                write(
                    root,
                    "test_workers.py",
                    """from engtest import param

calls = 0

@param(1)
@param(2)
def test_worker(row):
    global calls
    calls += 1
    print(calls)
""",
                )

                result = run_engtest(root, *args)

                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                manifest = read_run(root)
                self.assertEqual(manifest["workers"], 0)
                self.assertIsNone(manifest["seed"])
                self.assertEqual(manifest["replay_args"], ["-n", "0"])
                self.assertEqual(
                    [test["stdout"] for test in manifest["tests"]], ["1\n", "2\n"]
                )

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
