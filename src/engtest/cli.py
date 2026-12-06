"""
Command-line entry point for engtest.
"""

import argparse
import enum
import pathlib
import secrets
import time

from engtest.discovery import discover
from engtest.execution import run_tests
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

    Print the seed before discovery so the execution order can be replayed.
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
    parser.add_argument("--seed", type=int, help="reproduce test order with this seed")
    args = parser.parse_args()

    if not __debug__:
        parser.error("Python optimization disables assert statements")

    seed = args.seed if args.seed is not None else secrets.randbits(64)
    print(f"Seed: {seed}", flush=True)
    start = time.perf_counter()
    root = pathlib.Path.cwd()
    with prepend_import_path(root):
        discovery = discover(root, args.target)
        results = run_tests(discovery.tests, seed)

    report(results, discovery.errors, time.perf_counter() - start, args.target)
    if discovery.errors:
        return ExitCode.DISCOVERY_ERROR
    if any(result.failure is not None for result in results):
        return ExitCode.TEST_FAILURE
    if not results:
        return ExitCode.NO_TESTS
    return ExitCode.SUCCESS
