"""
Command-line entry point for engtest.
"""

import argparse
import enum
import pathlib
import secrets
import sys
import time

from engtest.discovery import discover
from engtest.events import RunFinished, RunStarted
from engtest.execution import run_tests
from engtest.module_loading import prepend_import_path
from engtest.reporting import TerminalReporter, report_discovery_errors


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
        "function pattern using '*' or an exact Test ID with a row index",
    )
    parser.add_argument("--seed", type=int, help="reproduce test order with this seed")
    parser.add_argument(
        "--full-traceback", action="store_true", help="show complete test tracebacks"
    )
    args = parser.parse_args()

    if not __debug__:
        parser.error("Python optimization disables assert statements")

    seed = args.seed if args.seed is not None else secrets.randbits(64)
    start = time.perf_counter()
    root = pathlib.Path.cwd()
    with prepend_import_path(root):
        discovery = discover(root, args.target)
        report_discovery_errors(discovery.errors, sys.stderr)
        with TerminalReporter(
            sys.stdout, root, full_traceback=args.full_traceback
        ) as reporter:
            reporter.consume(
                RunStarted(
                    tuple(test.id for test in discovery.tests),
                    seed,
                    args.target,
                    len(discovery.errors),
                )
            )
            results = run_tests(discovery.tests, seed, on_result=reporter.consume)
            reporter.consume(RunFinished(time.perf_counter() - start))

    if discovery.errors:
        return ExitCode.DISCOVERY_ERROR
    if any(result.failure is not None for result in results):
        return ExitCode.TEST_FAILURE
    if not results:
        return ExitCode.NO_TESTS
    return ExitCode.SUCCESS
