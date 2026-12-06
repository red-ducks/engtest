"""
Discover CLI tests from the working directory or a selected directory.
"""

import pathlib
import re

from engtest import param
from integration.cli_support import (
    PASSING_TEST,
    run_engtest,
    temporary_project,
    write,
)


def test_recursive_discovery_groups_passes_by_directory() -> None:
    """
    Test Files with the same parent directory share an overview row.
    Discovery skips helpers and virtual environments.
    """
    with temporary_project() as root:
        write(root, "test_runner.py", PASSING_TEST)
        write(root, "test_more.py", PASSING_TEST)
        write(root, "nested/test_runner.py", PASSING_TEST)
        write(root, "nested/test_more.py", "def test_two():\n    assert True\n")
        write(root, "helper.py", "raise RuntimeError('not a test module')\n")
        write(
            root, ".venv/test_ignored.py", "raise RuntimeError('not a project test')\n"
        )

        result = run_engtest(root)

        assert result.returncode == 0, result.stderr + result.stdout
        assert re.search(r"(?m)^✓ \.\s+2 passed\s+\d+ms$", result.stdout), result.stdout
        assert re.search(r"(?m)^✓ nested\s+2 passed\s+\d+ms$", result.stdout), (
            result.stdout
        )
        assert re.search(r"(?m)^4 passed\s+\d+\.\d+s$", result.stdout), result.stdout
        assert "test_runner.py" not in result.stdout
        assert "test_more.py" not in result.stdout
        assert "test_success" not in result.stdout
        assert "\x1b" not in result.stdout


@param("relative")
@param("absolute")
def test_directory_target_runs_tests_in_its_tree(path_kind: str) -> None:
    """
    Relative and absolute directory targets collect the same subtree.
    """
    with temporary_project() as root:
        write(root, "tests/unit/test_runner.py", PASSING_TEST)
        write(root, "tests/unit/nested/test_runner.py", PASSING_TEST)
        write(root, "tests/unit/helper.py", "raise RuntimeError('not a test file')")
        write(
            root, "tests/other/test_runner.py", "raise RuntimeError('outside target')"
        )
        write(root, "test_runner.py", "raise RuntimeError('outside target')")

        directory = pathlib.Path("tests/unit")
        target = root.resolve() / directory if path_kind == "absolute" else directory
        result = run_engtest(root, str(target))

        assert result.returncode == 0, result.stderr + result.stdout
        assert re.search(r"✓ tests/unit\s+1 passed", result.stdout), result.stdout
        assert re.search(r"✓ tests/unit/nested\s+1 passed", result.stdout), (
            result.stdout
        )
        assert re.search(r"(?m)^2 passed\s+\d+\.\d+s$", result.stdout), result.stdout


def test_explicit_hidden_directory_applies_exclusions_to_subdirectories() -> None:
    """
    Selecting a hidden directory starts discovery there.
    """
    with temporary_project() as root:
        write(root, ".fixtures/nested/test_runner.py", PASSING_TEST)
        write(root, ".fixtures/env/pyvenv.cfg", "")
        for directory in (".hidden", "__pycache__", "env"):
            write(
                root,
                f".fixtures/{directory}/test_ignored.py",
                "raise RuntimeError('excluded directory')",
            )

        result = run_engtest(root, ".fixtures")

        assert result.returncode == 0, result.stderr + result.stdout
        assert re.search(r"✓ \.fixtures/nested\s+1 passed", result.stdout), (
            result.stdout
        )


def test_directory_target_outside_working_directory() -> None:
    """
    An external directory uses an absolute group path and can import from CWD.
    """
    with temporary_project() as root:
        write(root, "suite_helper.py", "value = 42")
        with temporary_project() as external:
            path = external.resolve() / "test_runner.py"
            path.write_text(
                "from suite_helper import value\n"
                "def test_success():\n"
                "    assert value == 42\n",
                encoding="utf-8",
            )
            result = run_engtest(root, str(path.parent))

        assert result.returncode == 0, result.stderr + result.stdout
        overview = re.sub(r"\s+1 passed\s+\d+ms(?=\s|$)", "", result.stdout)
        assert f"✓{''.join(path.parent.as_posix().split())}" in "".join(
            overview.split()
        ), result.stdout
        assert re.search(r"(?m)^1 passed\s+\d+\.\d+s$", result.stdout), result.stdout


@param()
@param("tests")
def test_discovery_errors_are_reported_alongside_valid_tests(*args: str) -> None:
    """
    A passing test in another file does not mask a discovery error.
    """
    with temporary_project() as root:
        write(root, "tests/test_good.py", PASSING_TEST)
        write(
            root,
            "tests/test_import.py",
            "raise ImportError('deliberate import failure')\n",
        )
        write(root, "tests/test_syntax.py", "def test_invalid(\n")
        write(root, "tests/test_exit.py", "raise SystemExit(0)\n")

        result = run_engtest(root, *args)

        assert result.returncode == 2, result.stderr + result.stdout
        assert re.search(r"✓ tests\s+1 passed", result.stdout), result.stdout
        assert "3 discovery errors" in result.stdout
        assert "ERROR tests/test_import.py:" in result.stderr
        assert "ImportError: deliberate import failure" in result.stderr
        assert "ERROR tests/test_syntax.py:" in result.stderr
        assert "SyntaxError:" in result.stderr
        assert "ERROR tests/test_exit.py:" in result.stderr
        assert "SystemExit: 0" in result.stderr
