"""
Report command usage, replay seeds, and test execution failures.
"""

import re

from integration.cli_support import (
    ADDITION_TEST,
    PASS_ID_PATTERN,
    run_engtest,
    temporary_project,
    write,
)


def test_help_lists_directory_targets() -> None:
    """
    The command's help describes directory targets and function patterns.
    """
    with temporary_project() as root:
        result = run_engtest(root, "--help")

        assert result.returncode == 0, result.stderr
        assert "DIR | FILE[::FUNCTION_PATTERN]" in result.stdout
        assert "directory to search recursively" in result.stdout


def test_reported_seed_replays_execution_order() -> None:
    """
    Passing the printed seed replays the order of an unseeded run.
    """
    with temporary_project() as root:
        write(
            root,
            "test_math.py",
            ADDITION_TEST,
            "def test_division():\n    assert 6 // 2 == 3\n",
            "def test_subtraction():\n    assert 5 - 2 == 3\n",
        )

        result = run_engtest(root)
        seed = re.search(r"^Seed: (\d+)$", result.stdout, re.MULTILINE)
        if seed is None:
            raise AssertionError(f"Missing seed in runner output:\n{result.stdout}")
        replay = run_engtest(root, "--seed", seed[1])

        assert result.returncode == 0, result.stderr + result.stdout
        assert replay.returncode == 0, replay.stderr + replay.stdout
        original_order = PASS_ID_PATTERN.findall(result.stdout)
        assert len(original_order) == 3
        assert PASS_ID_PATTERN.findall(replay.stdout) == original_order


def test_non_integer_seed_exits_with_a_usage_error() -> None:
    """
    A non-integer seed is a usage error, so stderr identifies --seed.
    """
    with temporary_project() as root:
        result = run_engtest(root, "--seed", "abc")

        assert result.returncode == 2, result.stderr + result.stdout
        assert "--seed" in result.stderr


def test_system_exit_cannot_report_success() -> None:
    """
    A test raising SystemExit(0) still makes the CLI exit with code 1.
    """
    with temporary_project() as root:
        write(root, "test_exit.py", "def test_exit():\n    raise SystemExit(0)\n")

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        assert "SystemExit: 0" in result.stdout
        assert "0 passed, 1 failed" in result.stdout


def test_discovery_and_test_output_are_captured_in_run_json() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_output.py",
            """import os
import sys

print("import output")
saved_stdout = sys.stdout

def test_pass():
    print("test output", file=saved_stdout, flush=True)
    print("test stderr", file=sys.stderr)
    os.write(1, b"descriptor output\\n")
""",
        )

        result = run_engtest(root, "--seed", "0")

        assert result.returncode == 0, result.stderr + result.stdout
        assert "import output" not in result.stdout
        assert "test output" not in result.stdout
        assert "descriptor output" not in result.stdout
        assert result.stderr == ""
