"""
Report command usage, replay seeds, and test execution failures.
"""

import importlib.metadata
import json
import os
import re
import shlex
import shutil
from pathlib import Path

from engtest import data, param
from integration.cli_support import (
    ADDITION_TEST,
    executed_ids,
    invoke_cli,
    read_run,
    run_engtest,
    write,
)

# --- Helpers ---


def _invalid_project() -> Path:
    """
    Create a project that would fail if the command loaded its settings.
    """
    root = data.tempdir()
    shutil.copyfile(Path(__file__).parent / "data/invalid-pyproject.toml.txt", root / "pyproject.toml")
    return root


# --- Tests ---


def test_help_lists_directory_targets() -> None:
    """
    The help describes directory targets, function patterns, and row labels.
    """
    root = data.tempdir()

    result = run_engtest(root, "--help")

    assert result.returncode == 0, result.stderr
    assert "DIR | FILE[::FUNCTION_PATTERN[ROW]]" in result.stdout
    assert "directory to search recursively" in result.stdout
    assert "lint" in result.stdout
    assert "coverage" in result.stdout
    assert "0 or 1" in result.stdout
    assert "up to N workers" in result.stdout


def test_success_is_one_line_even_when_imports_and_tests_write_output() -> None:
    """
    Capture import and test output without adding console lines.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/output_capture.py"), root / "test_output.py")

    result = run_engtest(root, "--seed", "0")

    assert result.returncode == 0, result.stderr + result.stdout
    assert re.fullmatch(r"PASS: 1 test passed in \d+\.\d{2}s\n", result.stdout)
    assert result.stderr == ""


def test_version_reports_installed_release() -> None:
    """
    Version works without a valid project and leaves no run diagnostics.
    """
    root = _invalid_project()

    result = run_engtest(root, "--version")

    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip() == importlib.metadata.version("engtest")
    assert not result.stderr
    assert not (root / ".engtest").exists()


@param(("-h",), "--workers", "engtest --all")
@param(("--help",), "--workers", "engtest --all")
@param(("lint", "-h"), "--json", "engtest lint src")
@param(("lint", "--help"), "--json", "engtest lint src")
@param(("coverage", "-h"), "FILE", "engtest coverage src")
@param(("coverage", "--help"), "FILE", "engtest coverage src")
def test_command_help(args: tuple[str, ...], option: str, example: str) -> None:
    """
    Help shows command-specific arguments and examples without loading the project.
    """
    root = _invalid_project()

    result = invoke_cli(root, *args)

    assert result.returncode == 0, result.stderr + result.stdout
    assert option in result.stdout
    assert example in result.stdout
    assert not result.stderr
    assert not (root / ".engtest").exists()


def test_version_after_delimiter_selects_directory() -> None:
    """
    Replay treats --version after the delimiter as a literal Target.
    """
    root = data.tempdir()
    write(root, "--version/test_math.py", ADDITION_TEST)

    result = run_engtest(root, "--seed", "42", "--", "--version")

    assert result.returncode == 0, result.stderr + result.stdout
    assert executed_ids(root) == ["--version/test_math.py::test_addition"]


def test_repeated_options_use_last_value() -> None:
    """
    A caller can override worker and seed defaults supplied by a wrapper.
    """
    root = data.tempdir()
    write(root, "test_math.py", ADDITION_TEST)

    result = run_engtest(root, "--all", "--all", "-n", "auto", "--workers", "0", "--seed", "1", "--seed", "2")

    assert result.returncode == 0, result.stderr + result.stdout
    assert read_run(root)["workers"] == 0
    assert read_run(root)["seed"] == 2


def test_install_completion() -> None:
    """
    Install command and option completion into an isolated Bash home.
    """
    root = data.tempdir()
    env = {**os.environ, "HOME": str(root), "USERPROFILE": str(root)}

    result = run_engtest(root, "--install-completion", "--shell", "bash", env=env)

    assert result.returncode == 0, result.stderr + result.stdout
    script = root / ".local/share/bash-completion/completions/engtest"
    assert str(script) in (root / ".bashrc").read_text()
    assert "--workers" in script.read_text()
    assert "coverage" in script.read_text()


# --- Failures ---


def test_reported_seed_replays_execution_order() -> None:
    """
    Replay the order even when the project has its own shlex module.
    """
    root = data.tempdir()
    target = "math suite/test_math.py::test_*"
    write(root, "shlex.py", '"""Project-local module."""')
    write(
        root,
        "math suite/test_math.py",
        "import shlex",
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
    replay_line = next(line for line in result.stdout.splitlines() if line.startswith("Replay: "))
    command, *args = shlex.split(replay_line.removeprefix("Replay: "))
    assert command == "engtest"
    assert args == ["--seed", str(seed), "--", target]

    replay = run_engtest(root, *args)

    assert replay.returncode == 1, replay.stderr + replay.stdout
    manifests = list(root.glob(".engtest/runs/*/run.json"))
    assert len(manifests) == 2
    replay_path = next(path for path in manifests if path.parent != trace_path.parent)
    replay_data = json.loads(replay_path.read_text(encoding="utf-8"))
    assert [test["id"] for test in replay_data["tests"]] == original_order
    assert trace_path.is_file()


@param(("--seed", "abc"), "--seed")
@param(("--seed", "2.5"), "--seed")
@param(("--workers", "-1"), "--workers")
@param(("-n", "0.5"), "-n")
@param(("--all", "tests"), "--all")
@param(("lint", "--seed", "1"), "--seed")
@param(("coverage", "--json"), "--json")
def test_usage_error_identifies_option(args: tuple[str, ...], option: str) -> None:
    """
    Invalid arguments identify the offending option before any tests run.
    """
    root = data.tempdir()

    result = invoke_cli(root, *args)

    assert result.returncode == 2, result.stderr + result.stdout
    assert option in result.stderr
    assert not result.stdout
    assert not (root / ".engtest").exists()


def test_system_exit_cannot_report_success() -> None:
    """
    A test raising SystemExit(0) still makes the CLI exit with code 1.
    """
    root = data.tempdir()
    write(root, "test_exit.py", "def test_exit():\n    raise SystemExit(0)\n")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    assert "SystemExit: 0" in result.stdout
    assert "0 passed, 1 failed" in result.stdout


@param("x" * 240, "x" * 240)
@param("x" * 241, "x" * 237 + "...")
@param("x" * 236 + "\x00z", "x" * 236 + "\\...")
def test_exception_excerpt_keeps_existing_truncation(message: str, excerpt: str) -> None:
    """
    Escape and truncate the displayed message at the existing character limit.
    """
    root = data.tempdir()
    write(root, "test_error.py", f"def test_error():\n    raise ValueError({message!r})\n")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    assert f"  Exception: ValueError: {excerpt}" in result.stdout.splitlines()


def test_failed_run_prints_assertion_values_and_keeps_full_diagnostics_in_json() -> None:
    """
    Report the failed assertion and retain the full captured diagnostics.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/assertion_failure.py.txt"), root / "test_cart.py")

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
    """
    Show nested dictionary, list, and set edits in the CLI and JSON trace.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/nested_collections.py"), root / "test_cart.py")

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
    """
    Align rows around a missing item and report a changed field at its actual index.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/missing_rows.py"), root / "test_rows.py")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    assert result.stdout.splitlines()[-4:-1] == [
        "  Diff:",
        "    [1]: missing item {'id': 2}",
        "    [2]['count']: expected 1, got 0",
    ]


def test_collection_diff_does_not_recompute_assertion_operands() -> None:
    """
    Report the assertion source for a computed operand and call the loader once.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/computed_operand.py"), root / "test_loader.py")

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
    """
    Report one extra item when an insertion splits a run of equal values.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/repeated_items.py"), root / "test_items.py")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    assert result.stdout.splitlines()[-3:-1] == ["  Diff:", "    [1]: extra item 1"]


def test_list_diff_aligns_unhashable_items_using_equality() -> None:
    """
    Match an unhashable list item with a hashable item that compares equal.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/unhashable_items.py"), root / "test_items.py")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    assert result.stdout.splitlines()[-4:-1] == [
        "  Diff:",
        "    [0]: missing item 'inserted'",
        "    [1]: expected 'new', got 'old'",
    ]


def test_long_diff_path_keeps_expected_and_actual_values_visible() -> None:
    """
    Keep both values visible in the CLI and the full key path in the trace.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/long_key.py"), root / "test_long_key.py")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    lines = result.stdout.splitlines()
    assert lines[-3] == "  Diff:"
    assert lines[-2].endswith("...: expected 2, got 1")
    trace_path = root / lines[-1].removeprefix("  Trace: ")
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    assert trace["assertion"]["diff"][0]["path"] == f"[{'x' * 300!r}]"


def test_unsupported_scalar_keeps_report_when_metaclass_equality_raises() -> None:
    """
    Preserve the original scalar assertion report when comparing its type would raise.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/scalar_metaclass.py"), root / "test_scalar.py")

    result = run_engtest(root)

    assert result.returncode == 1, result.stderr + result.stdout
    assert result.stdout.splitlines()[-5:-1] == [
        '  Assertion: assert actual == expected, "original assertion"',
        "  Expected: Scalar()",
        "  Actual: Scalar()",
        "  Message: original assertion",
    ]


def test_exception_summary_identifies_failure_and_call_site() -> None:
    """
    Report the exception and the Test File call site.
    """
    root = data.tempdir()
    shutil.copyfile(data.path("reporting/exception_call_site/user.py.txt"), root / "user.py")
    shutil.copyfile(
        data.path("reporting/exception_call_site/test_user.py.txt"),
        root / "test_user.py",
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


@param("0")
@param("2")
def test_capture_preserves_row_diagnostics(workers: str) -> None:
    """
    Preserve full failure output for each row after clearing its Python view.
    """
    root = data.tempdir()
    fixture = Path(__file__).parent / "data" / "capture_rows.py"
    shutil.copyfile(fixture, root / "test_capture.py")

    result = run_engtest(root, "-n", workers)

    assert result.returncode == 1, result.stderr + result.stdout
    assert result.stdout.count("ValueError: intentional failure") == 2
    traces = [json.loads(path.read_text(encoding="utf-8")) for path in root.glob(".engtest/runs/*/f*.json")]
    assert sorted(trace["stdout"] for trace in traces) == [
        "first\nchild\nready\nfirst\n",
        "second\nchild\nready\nsecond\n",
    ]
    assert all(trace["stderr"] == "descriptor\nbefore\nafter\n" for trace in traces)
