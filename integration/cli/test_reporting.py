"""
Report command usage, replay seeds, and test execution failures.
"""

import json
import re
import shlex

from integration.cli_support import (
    ADDITION_TEST,
    executed_ids,
    read_run,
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
        target = "math suite/test_math.py::test_*"
        write(
            root,
            "math suite/test_math.py",
            ADDITION_TEST,
            "def test_division():\n    assert 6 // 2 == 3\n",
            "def test_subtraction():\n    assert 5 - 2 == 4\n",
        )

        result = run_engtest(root, target)
        assert result.returncode == 1, result.stderr + result.stdout
        manifest = read_run(root)
        seed = manifest["seed"]
        assert f"Seed: {seed}\n" in result.stdout
        original_order = executed_ids(root)
        assert len(original_order) == 3
        trace_path = next(root.glob(".engtest/runs/*/f001.json"))
        replay_line = next(
            line for line in result.stdout.splitlines() if line.startswith("Replay: ")
        )
        command, *args = shlex.split(replay_line.removeprefix("Replay: "))
        assert command == "engtest"
        assert args == ["--seed", str(seed), "--", target]

        replay = run_engtest(root, *args)

        assert replay.returncode == 1, replay.stderr + replay.stdout
        manifests = list(root.glob(".engtest/runs/*/run.json"))
        assert len(manifests) == 2
        replay_path = next(
            path for path in manifests if path.parent != trace_path.parent
        )
        replay_data = json.loads(replay_path.read_text(encoding="utf-8"))
        assert [test["id"] for test in replay_data["tests"]] == original_order
        assert trace_path.is_file()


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


def test_success_is_one_line_even_when_imports_and_tests_write_output() -> None:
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
        assert re.fullmatch(r"PASS: 1 test passed in \d+\.\d{2}s\n", result.stdout)
        assert result.stderr == ""
