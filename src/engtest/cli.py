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
from engtest.configuration import WorkerCount, load_configuration
from engtest.diagnostics import TracePaths, write_diagnostics
from engtest.discovery import discover
from engtest.execution import RunResult, run_tests
from engtest.line_coverage import CoverageCollector
from engtest.module_loading import prepend_import_path
from engtest.parallel import run_parallel, worker_count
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
        metavar="DIR | FILE[::FUNCTION_PATTERN[ROW]]",
        nargs="?",
        help="directory to search recursively or test file with an optional "
        "function pattern using '*' and exact parameter row label",
    )
    parser.add_argument("--seed", type=int, help="shuffle tests with this seed")
    parser.add_argument(
        "-n",
        "--workers",
        type=_parse_workers,
        metavar="auto | N",
        help="number of worker processes (defaults to auto, with 0 for serial execution)",
    )
    args = parser.parse_args()

    if not __debug__:
        parser.error("Python optimization disables assert statements")

    start = time.perf_counter()
    root = pathlib.Path.cwd()
    config_path = root / "pyproject.toml"
    try:
        config = load_configuration(config_path, workers_override=args.workers)
    except (OSError, TypeError, ValueError) as exc:
        parser.error(f"{config_path}: {exc}")

    seed = args.seed
    if seed is None and config.random_order:
        seed = secrets.randbits(64)
    collector = CoverageCollector(root, args.target)
    with prepend_import_path(root):
        with collector.collect():
            with capture_output() as discovery_output:
                discovery = discover(root, args.target)
            count = worker_count(config.workers, len(discovery.tests))
            collector.switch("runner")
            if count <= 1:
                execution = run_tests(discovery.tests, seed, collector.case)
        if count > 1:
            coverage = collector.result(count, [], "parent")
            execution = run_parallel(
                root, args.target, discovery, seed, count, coverage
            )
        else:
            coverage = collector.result(count, discovery.tests)

    if coverage.unavailable:
        print(f"WARNING Coverage uncollected: {coverage.unavailable}", file=sys.stderr)
    run = RunResult(
        root,
        args.target,
        seed,
        time.perf_counter() - start,
        execution.tests,
        discovery.errors + execution.discovery_errors,
        discovery_output,
        config.workers,
    )
    exit_code = _exit_code(run)
    try:
        paths = write_diagnostics(run, coverage)
    except OSError as exc:
        print(f"ERROR Could not write run diagnostics: {exc}", file=sys.stderr)
        if exit_code == ExitCode.SUCCESS:
            return ExitCode.DISCOVERY_ERROR
        paths = TracePaths()
    report(run, paths)
    return exit_code


def _parse_workers(value: str) -> WorkerCount:
    if value == "auto":
        return "auto"
    try:
        count = int(value)
    except ValueError:
        count = -1
    if count < 0:
        raise argparse.ArgumentTypeError('expected "auto" or a non-negative integer')
    return count


def _exit_code(run: RunResult) -> ExitCode:
    if run.discovery_errors:
        return ExitCode.DISCOVERY_ERROR
    if any(result.failure is not None for result in run.tests):
        return ExitCode.TEST_FAILURE
    if not run.tests:
        return ExitCode.NO_TESTS
    return ExitCode.SUCCESS
