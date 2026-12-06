"""
Check the installed command independently of engtest's own test runner.
"""

import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

# ---- Helpers ----

ADDITION_TEST = "def test_addition():\n    assert 1 + 2 == 3\n"
PASSING_TEST = "def test_success():\n    assert True\n"
FAILING_TEST = "def test_failure():\n    assert False, 'deliberate failure'\n"
PASS_ID_PATTERN = re.compile(r"^PASS (\S+)", re.MULTILINE)


class RunnerIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = pathlib.Path(temp_dir.name)

    def write(self, path: str, *sources: str) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("\n".join(sources), encoding="utf-8")

    def run_engtest(self, *args: str) -> subprocess.CompletedProcess[str]:
        executable = pathlib.Path(sys.executable).with_name(
            "engtest.exe" if os.name == "nt" else "engtest"
        )
        return subprocess.run(
            [executable, *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    # ---- Tests ----

    def test_recursive_discovery_reports_passes_with_distinct_ids(self) -> None:
        """
        IDs distinguish identically named tests in different directories.

        Discovery skips helpers and virtual environments.
        """
        self.write("test_runner.py", PASSING_TEST)
        self.write("nested/test_runner.py", PASSING_TEST)
        self.write("nested/test_more.py", "def test_two():\n    assert True\n")
        self.write("helper.py", "raise RuntimeError('not a test module')\n")
        self.write(
            ".venv/test_ignored.py", "raise RuntimeError('not a project test')\n"
        )

        result = self.run_engtest()

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        order = PASS_ID_PATTERN.findall(result.stdout)
        self.assertCountEqual(
            order,
            [
                "test_runner.py::test_success",
                "nested/test_runner.py::test_success",
                "nested/test_more.py::test_two",
            ],
        )
        self.assertRegex(result.stdout, r"3 passed, 0 failed.* in \d+\.\d+s")

    def test_directory_target_runs_tests_in_its_tree(self) -> None:
        """
        Relative and absolute directory targets collect the same subtree.
        """
        self.write("tests/unit/test_runner.py", PASSING_TEST)
        self.write("tests/unit/nested/test_runner.py", PASSING_TEST)
        self.write("tests/unit/helper.py", "raise RuntimeError('not a test file')")
        self.write("tests/other/test_runner.py", "raise RuntimeError('outside target')")
        self.write("test_runner.py", "raise RuntimeError('outside target')")

        directory = pathlib.Path("tests/unit")
        for target in (directory, self.root.resolve() / directory):
            with self.subTest(target=target):
                result = self.run_engtest(str(target))

                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertCountEqual(
                    PASS_ID_PATTERN.findall(result.stdout),
                    [
                        "tests/unit/test_runner.py::test_success",
                        "tests/unit/nested/test_runner.py::test_success",
                    ],
                )

    def test_explicit_hidden_directory_applies_exclusions_to_subdirectories(
        self,
    ) -> None:
        """
        Selecting a hidden directory starts discovery there.
        """
        self.write(".fixtures/nested/test_runner.py", PASSING_TEST)
        self.write(".fixtures/env/pyvenv.cfg", "")
        for directory in (".hidden", "__pycache__", "env"):
            self.write(
                f".fixtures/{directory}/test_ignored.py",
                "raise RuntimeError('excluded directory')",
            )

        result = self.run_engtest(".fixtures")

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(
            PASS_ID_PATTERN.findall(result.stdout),
            [".fixtures/nested/test_runner.py::test_success"],
        )

    def test_directory_target_outside_working_directory(self) -> None:
        """
        An external directory uses absolute test IDs and can import from CWD.
        """
        self.write("suite_helper.py", "value = 42")
        with tempfile.TemporaryDirectory() as external:
            path = pathlib.Path(external).resolve() / "test_runner.py"
            path.write_text(
                "from suite_helper import value\n"
                "def test_success():\n"
                "    assert value == 42\n",
                encoding="utf-8",
            )
            result = self.run_engtest(str(path.parent))

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn(f"PASS {path.as_posix()}::test_success", result.stdout)

    def test_help_lists_directory_targets(self) -> None:
        """
        The command's help describes directory targets and function patterns.
        """
        result = self.run_engtest("--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DIR | FILE[::FUNCTION_PATTERN]", result.stdout)
        self.assertIn("directory to search recursively", result.stdout)

    def test_reported_seed_replays_execution_order(self) -> None:
        """
        Passing the printed seed replays the order of an unseeded run.
        """
        self.write(
            "test_math.py",
            ADDITION_TEST,
            "def test_division():\n    assert 6 // 2 == 3\n",
            "def test_subtraction():\n    assert 5 - 2 == 3\n",
        )

        result = self.run_engtest()
        seed = re.search(r"^Seed: (\d+)$", result.stdout, re.MULTILINE)
        if seed is None:
            self.fail(f"Missing seed in runner output:\n{result.stdout}")
        replay = self.run_engtest("--seed", seed[1])

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(replay.returncode, 0, replay.stderr + replay.stdout)
        original_order = PASS_ID_PATTERN.findall(result.stdout)
        self.assertEqual(len(original_order), 3)
        self.assertEqual(
            PASS_ID_PATTERN.findall(replay.stdout),
            original_order,
        )

    def test_file_selection_reports_only_the_selected_file(self) -> None:
        """
        File selection skips imports from other test files.

        The report includes module-level tests from the selected file.
        """
        self.write(
            "tests/test_runner.py",
            PASSING_TEST,
            FAILING_TEST,
            "def test_exception():\n    raise RuntimeError('unexpected')\n",
            "class TestExample:\n    def test_method(self):\n        assert False\n",
        )
        self.write("test_other.py", "raise RuntimeError('unselected module')\n")

        result = self.run_engtest("tests/test_runner.py", "--seed", "12345")

        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("Seed: 12345", result.stdout)
        self.assertIn("PASS tests/test_runner.py::test_success", result.stdout)
        self.assertIn("1 passed, 2 failed", result.stdout)
        self.assertIn("RuntimeError: unexpected", result.stdout)
        self.assertNotIn("test_method", result.stdout)

    def test_function_selection_reports_only_the_selected_failure(self) -> None:
        """
        A function selector reports the selected failure and its traceback.

        The other functions in the file are skipped.
        """
        self.write("tests/test_runner.py", PASSING_TEST, FAILING_TEST)

        result = self.run_engtest("tests/test_runner.py::test_failure")

        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("FAIL tests/test_runner.py::test_failure", result.stdout)
        self.assertIn("Traceback (most recent call last)", result.stdout)
        self.assertIn("AssertionError: deliberate failure", result.stdout)
        self.assertIn("0 passed, 1 failed", result.stdout)
        self.assertNotIn("test_success", result.stdout)

    def test_function_selection_runs_each_parameter_row(self) -> None:
        """
        Each decorator gets an independent result with an ID in declaration order.
        """
        self.write(
            "test_math.py",
            """from engtest import param

@param(1, 2, 4)
@param(2, 3, 5)
@param(0, 0, 0)
def test_add(a: int, b: int, expected: int):
    assert a + b == expected
""",
            PASSING_TEST,
        )

        result = self.run_engtest("test_math.py::test_add", "--seed", "12345")

        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertIn("FAIL test_math.py::test_add[0]", result.stdout)
        self.assertIn("PASS test_math.py::test_add[1]", result.stdout)
        self.assertIn("PASS test_math.py::test_add[2]", result.stdout)
        self.assertIn("2 passed, 1 failed, 0 discovery errors", result.stdout)
        self.assertNotIn("test_success", result.stdout)

    def test_function_pattern_runs_matching_functions_and_parameter_rows(self) -> None:
        """
        A wildcard matches function names in the selected file and runs every
        parameter row for each match.
        """
        self.write(
            "test_math.py",
            """from engtest import param

def test_add():
    assert 1 + 2 == 3

@param(1, 2, 3)
@param(-2, 5, 3)
def test_add_with_inputs(a, b, expected):
    assert a + b == expected
""",
            FAILING_TEST,
        )
        self.write("test_other.py", "raise RuntimeError('unselected module')\n")

        result = self.run_engtest("test_math.py::test_add*")

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertCountEqual(
            PASS_ID_PATTERN.findall(result.stdout),
            [
                "test_math.py::test_add",
                "test_math.py::test_add_with_inputs[0]",
                "test_math.py::test_add_with_inputs[1]",
            ],
        )

    def test_function_pattern_supports_leading_and_multiple_wildcards(self) -> None:
        """
        A pattern can match the whole file or constrain parts of a name.
        """
        self.write("test_math.py", ADDITION_TEST, PASSING_TEST)

        for pattern, expected in (
            ("*", ["test_math.py::test_addition", "test_math.py::test_success"]),
            ("*add*tion", ["test_math.py::test_addition"]),
        ):
            with self.subTest(pattern=pattern):
                result = self.run_engtest(f"test_math.py::{pattern}")

                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertCountEqual(PASS_ID_PATTERN.findall(result.stdout), expected)

    def test_function_selection_skips_non_string_module_keys(self) -> None:
        """
        A module can contain globals that cannot be Python function names.
        """
        self.write("test_math.py", "globals()[1] = None\n", ADDITION_TEST)

        for pattern in ("test_addition", "test_add*"):
            with self.subTest(pattern=pattern):
                result = self.run_engtest(f"test_math.py::{pattern}")

                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertEqual(
                    PASS_ID_PATTERN.findall(result.stdout),
                    ["test_math.py::test_addition"],
                )

    def test_invalid_parameter_row_preserves_valid_rows_and_their_ids(self) -> None:
        """
        A binding error is reported at discovery, and valid rows still run.
        """
        self.write(
            "test_math.py",
            """from engtest import param

@param(2, 3, 4)
@param()
@param(5, 6)
def test_add(a=2, b=3, /):
    assert a + b in (5, 11)
""",
            PASSING_TEST,
        )

        result = self.run_engtest()

        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
        self.assertIn(
            "ERROR test_math.py::test_add[0]: Invalid parameter row:", result.stderr
        )
        self.assertIn("PASS test_math.py::test_add[1]", result.stdout)
        self.assertIn("PASS test_math.py::test_add[2]", result.stdout)
        self.assertIn("PASS test_math.py::test_success", result.stdout)
        self.assertIn("3 passed, 0 failed, 1 discovery errors", result.stdout)

    @unittest.skipIf(sys.version_info < (3, 14), "requires deferred annotations")
    def test_parameter_binding_does_not_evaluate_annotations(self) -> None:
        """
        A type available only to a type checker does not prevent collection.
        """
        self.write(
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

        result = self.run_engtest()

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("PASS test_math.py::test_value[0]", result.stdout)

    def test_parameter_binding_uses_the_decorated_function(self) -> None:
        """
        A decorator can supply an argument when the runner calls the test.
        """
        self.write(
            "test_math.py",
            """import os
from unittest.mock import patch

from engtest import param

@param()
@patch("os.getcwd")
def test_cwd(mock_getcwd):
    assert os.getcwd is mock_getcwd
""",
        )

        result = self.run_engtest()

        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("PASS test_math.py::test_cwd[0]", result.stdout)

    def test_discovery_errors_are_reported_alongside_valid_tests(self) -> None:
        """
        A passing test in another file does not mask a discovery error.
        """
        self.write("tests/test_good.py", PASSING_TEST)
        self.write(
            "tests/test_import.py", "raise ImportError('deliberate import failure')\n"
        )
        self.write("tests/test_syntax.py", "def test_invalid(\n")
        self.write("tests/test_exit.py", "raise SystemExit(0)\n")

        for args in ((), ("tests",)):
            with self.subTest(args=args):
                result = self.run_engtest(*args)

                self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
                self.assertIn("PASS tests/test_good.py::test_success", result.stdout)
                self.assertIn("3 discovery errors", result.stdout)
                for message in (
                    "ERROR tests/test_import.py:",
                    "ImportError: deliberate import failure",
                    "ERROR tests/test_syntax.py:",
                    "SyntaxError:",
                    "ERROR tests/test_exit.py:",
                    "SystemExit: 0",
                ):
                    self.assertIn(message, result.stderr)

    def test_empty_selections_exit_with_no_tests(self) -> None:
        """
        An empty selection exits with code 5.

        The check covers an empty suite or directory, a class-only file, and
        function names and patterns without a match.
        """
        self.write(
            "test_empty.py", "class TestExample:\n    def test_method(self): pass\n"
        )
        (self.root / "empty").mkdir()
        for args in (
            (),
            ("empty",),
            ("test_empty.py",),
            ("test_empty.py::test_missing",),
        ):
            with self.subTest(args=args):
                result = self.run_engtest(*args)

                self.assertEqual(result.returncode, 5, result.stderr + result.stdout)
                message = f"No tests found for {args[0]}" if args else "No tests found"
                self.assertIn(message, result.stdout)

        self.write("test_math.py", ADDITION_TEST)
        for pattern in ("test_missing*", "test_Add*", "add*"):
            with self.subTest(pattern=pattern):
                result = self.run_engtest(f"test_math.py::{pattern}")

                self.assertEqual(result.returncode, 5, result.stderr + result.stdout)
                self.assertIn("No tests found", result.stdout)

    def test_invalid_targets_exit_with_an_error(self) -> None:
        """
        Missing paths and invalid function selectors exit with code 2.
        """
        self.write("test_math.py", ADDITION_TEST)
        self.write("test_directory.py/test_math.py", ADDITION_TEST)

        for target in (
            "test_missing.py",
            "missing_directory",
            "test_math.py::",
            "test_math.py::test_?*",
            "test_math.py::test_[a]*",
            "test_*.py::test_add*",
            "test_directory.py::test_addition",
            "test_directory.py::test_add*",
        ):
            with self.subTest(target=target):
                result = self.run_engtest(target)

                self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
                self.assertIn("ERROR ", result.stderr)

    @unittest.skipUnless(os.name == "posix", "requires POSIX parent path resolution")
    def test_missing_directory_cannot_select_its_parent(self) -> None:
        """
        An invalid path ending in ".." cannot select the current directory.
        """
        self.write("test_math.py", ADDITION_TEST)
        target = str(pathlib.Path("missing_directory") / "..")

        result = self.run_engtest(target)

        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
        self.assertIn(f"ERROR {target}:", result.stderr)

    def test_non_integer_seed_exits_with_a_usage_error(self) -> None:
        """
        A non-integer seed is a usage error, so stderr identifies --seed.
        """
        result = self.run_engtest("--seed", "abc")

        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
        self.assertIn("--seed", result.stderr)

    def test_system_exit_cannot_report_success(self) -> None:
        """
        A test raising SystemExit(0) still makes the CLI exit with code 1.
        """
        self.write("test_exit.py", "def test_exit():\n    raise SystemExit(0)\n")

        result = self.run_engtest()

        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("SystemExit: 0", result.stdout)
        self.assertIn("0 passed, 1 failed", result.stdout)
