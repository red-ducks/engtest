"""
Command-line entry point for engtest.
"""

import argparse
import enum
import pathlib
import secrets
import sys
import time

from engtest.capture import capture_output
from engtest.configuration import load_random_order
from engtest.diagnostics import TracePaths, write_diagnostics
from engtest.discovery import discover
from engtest.execution import RunResult, run_tests
from engtest.module_loading import prepend_import_path
from engtest.reporting import report


class ExitCode(enum.IntEnum):
    """
    Process exit codes for a completed run.

    Argparse also uses code 2 for invalid command-line arguments.
    """

    SUCCESS = 0
    TEST_FAILURE = 1
    DISCOVERY_ERROR = 2
    NO_TESTS = 5


def main() -> ExitCode:
    """
    Run the selected tests from the current working directory and report the
    results.

    Discovery errors take precedence over test failures in the exit code.
    """
    parser = argparse.ArgumentParser(description="Run ordinary Python test functions.")
    parser.add_argument(
        "target",
        metavar="DIR | FILE[::FUNCTION_PATTERN]",
        nargs="?",
        help="directory to search recursively or test file with an optional "
        "function pattern using '*'",
    )
    parser.add_argument("--seed", type=int, help="shuffle tests with this seed")
    args = parser.parse_args()

    if not __debug__:
        parser.error("Python optimization disables assert statements")

    start = time.perf_counter()
    root = pathlib.Path.cwd()
    config_path = root / "pyproject.toml"
    try:
        random_order = load_random_order(config_path)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(f"{config_path}: {exc}")

    seed = args.seed
    if seed is None and random_order:
        seed = secrets.randbits(64)
    with prepend_import_path(root):
        with capture_output() as discovery_output:
            discovery = discover(root, args.target)
        results = run_tests(discovery.tests, seed)

    run = RunResult(
        root,
        args.target,
        seed,
        time.perf_counter() - start,
        results,
        discovery.errors,
        discovery_output,
    )
    exit_code = _exit_code(run)
    try:
        paths = write_diagnostics(run)
    except OSError as exc:
        print(f"ERROR Could not write run diagnostics: {exc}", file=sys.stderr)
        if exit_code == ExitCode.SUCCESS:
            return ExitCode.DISCOVERY_ERROR
        paths = TracePaths()
    report(run, paths)
    return exit_code


def _exit_code(run: RunResult) -> ExitCode:
    if run.discovery_errors:
        return ExitCode.DISCOVERY_ERROR
    if any(result.failure is not None for result in run.tests):
        return ExitCode.TEST_FAILURE
    if not run.tests:
        return ExitCode.NO_TESTS
    return ExitCode.SUCCESS
