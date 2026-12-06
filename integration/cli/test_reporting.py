"""
Report command usage, replay seeds, and test execution failures.
"""

import re

from integration.cli_support import (
    FAILING_TEST,
    PASSING_TEST,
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
        assert "row index" in result.stdout


def test_reported_seed_replays_execution_order() -> None:
    """
    Passing the failure Seed replays the order of an unseeded run.
    """
    with temporary_project() as root:
        write(
            root,
            "test_math.py",
            "def record(name):",
            "    with open('order', 'a') as stream:",
            "        print(name, file=stream)",
            "def test_addition():",
            "    record('addition')",
            "def test_division():",
            "    record('division')",
            "    assert False",
            "def test_subtraction():",
            "    record('subtraction')",
        )

        result = run_engtest(root)
        seed = re.search(r"^Seed: (\d+)$", result.stdout, re.MULTILINE)
        if seed is None:
            raise AssertionError(f"Missing seed in runner output:\n{result.stdout}")
        order_file = root / "order"
        original_order = order_file.read_text()
        order_file.unlink()
        replay = run_engtest(root, "--seed", seed[1])

        assert result.returncode == 1, result.stderr + result.stdout
        assert replay.returncode == 1, replay.stderr + replay.stdout
        assert sorted(original_order.splitlines()) == [
            "addition",
            "division",
            "subtraction",
        ]
        assert order_file.read_text() == original_order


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
        assert re.search(r"(?m)^1 failed\s+\d+\.\d+s$", result.stdout), result.stdout


def test_exception_shows_its_cause_and_supports_a_full_traceback() -> None:
    """
    Show the failure in a helper and its caller without runner frames.
    """
    with temporary_project() as root:
        write(
            root, "helper.py", "def fail():", "    raise ValueError('invalid amount')"
        )
        write(
            root,
            "test_payment.py",
            "from helper import fail",
            "def test_charge():",
            "    try:",
            "        fail()",
            "    except ValueError as exc:",
            "        raise RuntimeError('charge failed') from exc",
        )

        result = run_engtest(root)
        assert result.returncode == 1, result.stderr + result.stdout
        assert "test_payment.py:6" in result.stdout
        assert "RuntimeError: charge failed" in result.stdout
        assert "ValueError: invalid amount" in result.stdout
        assert "helper.py:2" in result.stdout
        assert "test.function()" not in result.stdout

        full = run_engtest(root, "--full-traceback")
        assert full.returncode == 1, full.stderr + full.stdout
        assert "Traceback (most recent call last)" in full.stdout
        assert "test.function()" in full.stdout


def test_comparison_does_not_reexecute_properties() -> None:
    """
    A property can have side effects, so its value is left unspecified.
    """
    with temporary_project() as root:
        write(
            root,
            "test_property.py",
            "from pathlib import Path",
            "class Price:",
            "    @property",
            "    def total(self):",
            "        with Path('calls').open('a') as calls:",
            "            print('read', file=calls)",
            "        return 100",
            "def test_total():",
            "    assert Price().total == 80, 'wrong total'",
        )

        result = run_engtest(root)
        assert result.returncode == 1, result.stderr + result.stdout
        assert "wrong total" in result.stdout
        assert "Received" not in result.stdout
        assert (root / "calls").read_text() == "read\n"


def test_comparison_omits_unsafe_or_stale_values() -> None:
    """
    Diagnostics preserve the original failures after cleanup and lookups.
    """
    with temporary_project() as root:
        write(
            root,
            "test_assertions.py",
            "class Meta(type):",
            "    def __getattribute__(cls, name):",
            "        if name == '__dict__':",
            "            raise RuntimeError('unexpected metaclass lookup')",
            "        return super().__getattribute__(name)",
            "class Order(metaclass=Meta):",
            "    total = 100",
            "def test_order():",
            "    order = Order()",
            "    assert order.total == 80",
            "def test_cleanup():",
            "    total = 100",
            "    try:",
            "        assert total == 80",
            "    finally:",
            "        total = 90",
            PASSING_TEST,
        )

        result = run_engtest(root)
        assert result.returncode == 1, result.stderr + result.stdout
        assert "2 failed · 1 passed" in result.stdout
        assert "× test_order" in result.stdout
        assert "× test_cleanup" in result.stdout
        assert "Received" not in result.stdout
        assert result.stderr == ""


def test_capture_accepts_binary_output_and_closed_streams() -> None:
    """
    An ASCII console still reports failures with non-ASCII diagnostics.
    """
    with temporary_project() as root:
        write(
            root,
            "a_long_test_group_name_for_a_narrow_console/test_output.py",
            "import sys",
            "def test_output():",
            "    sys.stdout.close()",
            "    sys.stderr.buffer.write(bytes([255]))",
            "    assert False, 'café'",
            PASSING_TEST,
        )

        result = run_engtest(root, width=24, encoding="ascii")
        assert result.returncode == 1, result.stderr + result.stdout
        assert "x a_long_test" in result.stdout
        assert "1 failed  1 passed" in result.stdout
        assert "Assertion failed" in result.stdout
        assert r"caf\xe9" in result.stdout
        assert "Captured stderr" in result.stdout
        assert r"\xff" in result.stdout
        assert result.stderr == ""


def test_final_report_lists_every_directory_that_ran() -> None:
    """
    The final summary shows the entire selection even with many groups.
    """
    with temporary_project() as root:
        groups = [f"suite_{index:02}" for index in range(18)]
        for group in groups:
            write(root, f"{group}/test_ok.py", PASSING_TEST)
        write(root, "z_suite/test_failure.py", FAILING_TEST)

        result = run_engtest(root, width=32)
        assert result.returncode == 1, result.stderr + result.stdout
        assert re.findall(r"(?m)^✓ (suite_\d+)\s", result.stdout) == groups
        assert "× z_suite" in result.stdout
        assert "1 failed · 18 passed" in result.stdout
        assert "more groups" not in result.stdout
        assert "× test_failure" in result.stdout
        assert all(
            len(line) <= 32
            for line in result.stdout.splitlines()
            if not line.lstrip().startswith("engtest ")
        )


def test_long_directory_paths_wrap_in_the_final_report() -> None:
    """
    Paths with a shared prefix are distinguishable on a narrow terminal.
    """
    with temporary_project() as root:
        parent = "tests/very_long_directory_name"
        for name in ("authentication", "authorization"):
            write(root, f"{parent}/{name}/test_ok.py", PASSING_TEST)

        result = run_engtest(root, width=24)
        assert result.returncode == 0, result.stderr + result.stdout
        report = re.sub(r"\s+\d+ms(?=\s|$)", "", result.stdout)
        report = re.sub(r"\s+", "", report)
        assert f"{parent}/authentication" in report, result.stdout
        assert f"{parent}/authorization" in report, result.stdout


def test_directory_names_stay_distinguishable_when_wrapped() -> None:
    """
    Significant spaces and wide characters remain visible in tight layouts.
    """
    with temporary_project() as root:
        for name in ("新設", "旧設", "with space", "with  space"):
            write(
                root,
                f"{name}/test_ok.py",
                "import time",
                "def test_ok():",
                "    time.sleep(0.012)",
            )

        result = run_engtest(root, width=8)
        assert result.returncode == 0, result.stderr + result.stdout
        report = re.sub(r"\s+", "", result.stdout)
        assert "✓新設" in report, result.stdout
        assert "✓旧設" in report, result.stdout
        assert r"✓with\x20\x20space" in report, result.stdout
