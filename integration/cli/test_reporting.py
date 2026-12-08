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


def test_failed_run_prints_assertion_values_and_keeps_full_diagnostics_in_json() -> (
    None
):
    with temporary_project() as root:
        write(
            root,
            "test_cart.py",
            """import os
import sys

class Unprintable:
    def __repr__(self):
        raise ValueError("broken repr")

def test_discount():
    unavailable = Unprintable()
    total = 100
    print("test output")
    os.write(2, b"descriptor stderr\\n")
    print("test stderr", file=sys.stderr)
    sys.tracebacklimit = 1
    assert True; assert total == 90
""",
        )

        result = run_engtest(root, "--seed", "48291")

        assert result.returncode == 1, result.stderr + result.stdout
        lines = result.stdout.splitlines()
        assert lines[0].startswith("FAIL: 0 passed, 1 failed in ")
        assert lines[1] == "Seed: 48291"
        assert lines[3:8] == [
            "FAIL test_cart.py::test_discount",
            "  Location: test_cart.py:15",
            "  Assertion: assert total == 90",
            "  Expected: 90",
            "  Actual: 100",
        ]
        assert len(lines) == 9
        assert result.stderr == ""

        trace_path = root / lines[8].removeprefix("  Trace: ")
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        assert trace["id"] == "test_cart.py::test_discount"
        assert trace["stdout"] == "test output\n"
        assert trace["stderr"] == "descriptor stderr\ntest stderr\n"
        assert trace["exceptions"][0]["type"] == "AssertionError"
        locals_ = trace["exceptions"][0]["frames"][-1]["locals"]
        assert locals_["total"] == "100"
        assert locals_["unavailable"] == "<unavailable repr for Unprintable>"
        assert "Traceback (most recent call last)" in trace["traceback"]
        assert "assert total == 90" in trace["traceback"]
        assert read_run(root)["seed"] == 48291


def test_collection_assertion_reports_nested_structural_diff() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_cart.py",
            """def test_cart():
    actual = {
        'items': ['apple', 'banana', 'pear'],
        'total': 12,
        'tags': {'sale', 'local'},
    }
    expected = {
        'items': ['apple', 'pear'],
        'total': 10,
        'tags': {'sale', 'organic'},
        'currency': 'GBP',
    }
    assert actual == expected, 'cart differs'
""",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        lines = result.stdout.splitlines()
        assert lines[-7:-1] == [
            "  Diff:",
            "    ['items'][1]: extra item 'banana'",
            "    ['total']: expected 10, got 12",
            "    ['tags']: missing member 'organic', extra member 'local'",
            "    ['currency']: missing key with expected value 'GBP'",
            "  Message: cart differs",
        ]
        trace_path = root / lines[-1].removeprefix("  Trace: ")
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        diff = trace["assertion"]["diff"]
        assert [(entry["path"], entry["kind"]) for entry in diff] == [
            ("['items'][1]", "extra_item"),
            ("['total']", "changed"),
            ("['tags']", "set_members"),
            ("['currency']", "missing_key"),
        ]
        assert diff[0]["actual"] == "'banana'"
        assert diff[1]["actual"] == "12"
        assert diff[1]["expected"] == "10"
        assert diff[2]["missing"] == ["'organic'"]
        assert diff[2]["extra"] == ["'local'"]
        assert diff[3]["expected"] == "'GBP'"


def test_list_literals_align_unchanged_dictionaries_across_missing_items() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_rows.py",
            """def test_rows():
    assert [{'id': 1}, {'id': 3}, {'id': 4, 'count': 0}] == [
        {'id': 1}, {'id': 2}, {'id': 3}, {'id': 4, 'count': 1},
    ]
""",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        assert result.stdout.splitlines()[-4:-1] == [
            "  Diff:",
            "    [1]: missing item {'id': 2}",
            "    [2]['count']: expected 1, got 0",
        ]


def test_collection_diff_does_not_recompute_assertion_operands() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_loader.py",
            """def load_items():
    print('loaded')
    return [1]

def test_items():
    assert load_items() == []
""",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        lines = result.stdout.splitlines()
        assert lines[-2] == "  Assertion: assert load_items() == []"
        trace_path = root / lines[-1].removeprefix("  Trace: ")
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        assert trace["stdout"] == "loaded\n"
        assert trace["assertion"] == {
            "source": "assert load_items() == []",
            "expected": None,
            "actual": None,
        }


def test_list_diff_aligns_repeated_items_across_an_insertion() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_items.py",
            "def test_items():\n    assert [0, 1, 0, 0] == [0, 0, 0]\n",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        assert result.stdout.splitlines()[-3:-1] == ["  Diff:", "    [1]: extra item 1"]


def test_list_diff_aligns_unhashable_items_using_equality() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_items.py",
            """class EqualToOne:
    def __eq__(self, other):
        return other == 1

def test_items():
    actual = [EqualToOne(), 'old', 'end']
    expected = ['inserted', 1, 'new', 'end']
    assert actual == expected
""",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        assert result.stdout.splitlines()[-4:-1] == [
            "  Diff:",
            "    [0]: missing item 'inserted'",
            "    [1]: expected 'new', got 'old'",
        ]


def test_long_diff_path_keeps_expected_and_actual_values_visible() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_long_key.py",
            """def test_long_key():
    key = 'x' * 300
    actual = {key: 1}
    expected = {key: 2}
    assert actual == expected
""",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        lines = result.stdout.splitlines()
        assert lines[-3] == "  Diff:"
        assert lines[-2].endswith("...: expected 2, got 1")
        trace_path = root / lines[-1].removeprefix("  Trace: ")
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        assert trace["assertion"]["diff"][0]["path"] == f"[{'x' * 300!r}]"


def test_unsupported_scalar_keeps_report_when_metaclass_equality_raises() -> None:
    with temporary_project() as root:
        write(
            root,
            "test_scalar.py",
            """class Meta(type):
    def __eq__(self, other):
        raise RuntimeError('metaclass equality')

class Scalar(metaclass=Meta):
    def __repr__(self):
        return 'Scalar()'

def test_scalar():
    actual, expected = Scalar(), Scalar()
    assert actual == expected, 'original assertion'
""",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        assert result.stdout.splitlines()[-5:-1] == [
            "  Assertion: assert actual == expected, 'original assertion'",
            "  Expected: Scalar()",
            "  Actual: Scalar()",
            "  Message: original assertion",
        ]


def test_exception_summary_identifies_failure_and_call_site() -> None:
    with temporary_project() as root:
        write(
            root,
            "user.py",
            """def create_user():
    payload = {}
    try:
        return payload["email"]
    except KeyError as cause:
        raise ValueError("invalid user") from cause
""",
        )
        write(
            root,
            "test_user.py",
            """from user import create_user

def run_creation():
    create_user()

test_create_user = run_creation
""",
        )

        result = run_engtest(root)

        assert result.returncode == 1, result.stderr + result.stdout
        assert "  Location: user.py:6" in result.stdout
        assert "  Exception: ValueError: invalid user" in result.stdout
        assert "  Called from: test_user.py:4" in result.stdout
        assert "KeyError" not in result.stdout
        trace_path = root / result.stdout.splitlines()[-1].removeprefix("  Trace: ")
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        cause = trace["exceptions"][trace["exceptions"][0]["cause"]]
        assert cause["type"] == "KeyError"
        assert cause["frames"][-1]["locals"]["payload"] == "{}"
