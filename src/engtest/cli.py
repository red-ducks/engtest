"""
Command-line entry point for engtest.
"""

import argparse
import contextlib
import dataclasses
import enum
import pathlib
import secrets
import sys
import time

from coverage.exceptions import CoverageException

from engtest.capture import CapturedOutput, capture_output
from engtest.configuration import (
    CoverageThresholds,
    WorkerCount,
    load_configuration,
)
from engtest.coverage_artifact import RunCoverage
from engtest.coverage_thresholds import source_digests, unmet_thresholds
from engtest.diagnostics import TracePaths, write_diagnostics
from engtest.discovery import Discovery, discover
from engtest.execution import ExecutionResult, RunResult, run_tests
from engtest.git_snapshot import GitSnapshot, SnapshotError, read_git_snapshot
from engtest.line_coverage import CoverageCollector
from engtest.module_loading import fresh_import_cache, prepend_import_path
from engtest.parallel import run_parallel, worker_count
from engtest.reporting import report
from engtest.selection import Selection, select
from engtest.selection_baseline import (
    build_baseline,
    environment_signature,
    load_baseline,
    save_baseline,
)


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
    if sys.argv[1:2] == ["lint"]:
        from engtest.lint._cli import run_lint

        return ExitCode(run_lint(sys.argv[2:]))

    if sys.argv[1:2] == ["coverage"]:
        return _coverage_command(sys.argv[2:])

    if sys.argv[1:2] == ["times"]:
        return _times_command(sys.argv[2:])

    return _run_command(_test_parser())


def _times_command(argv: list[str]) -> ExitCode:
    """
    Display durations from the latest saved run.
    """
    parser = argparse.ArgumentParser(
        prog="engtest times",
        description="List the latest run's test times from slowest to fastest.",
    )
    parser.parse_args(argv)
    from engtest.times_report import report_saved_times

    report_saved_times(pathlib.Path.cwd())
    return ExitCode.SUCCESS


def _coverage_command(argv: list[str]) -> ExitCode:
    """
    Render the latest coverage, optionally annotating one source file.
    """
    parser = argparse.ArgumentParser(
        prog="engtest coverage",
        description="Show coverage from the latest test run.",
    )
    parser.add_argument("file", nargs="?", type=pathlib.Path, help="show annotated source")
    args = parser.parse_args(argv)
    from engtest.coverage_report import report_saved_coverage

    report_saved_coverage(pathlib.Path.cwd(), args.file)
    return ExitCode.SUCCESS


def _test_parser() -> argparse.ArgumentParser:
    """
    Build the test-run parser with mutually exclusive Target and full-run options.
    """
    parser = argparse.ArgumentParser(
        description="Run ordinary Python test functions.",
        epilog=(
            "Use 'engtest times' to list the slowest tests first, 'engtest coverage' to view saved coverage "
            "or 'engtest lint' to check source structure."
        ),
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "target",
        metavar="DIR | FILE[::FUNCTION_PATTERN[ROW]]",
        nargs="?",
        help="directory to search recursively or test file with an optional "
        "function pattern using '*' and exact parameter row label",
    )
    scope.add_argument("--all", action="store_true", help="run the full test suite")
    parser.add_argument("--seed", type=int, help="shuffle tests with this seed")
    parser.add_argument(
        "-n",
        "--workers",
        type=_parse_workers,
        metavar="auto | N",
        help="number of worker processes (defaults to auto, with 0 for serial execution)",
    )
    return parser


def _run_command(parser: argparse.ArgumentParser) -> ExitCode:
    """
    Prepare the run from CLI options and publish the resulting diagnostics.
    """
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

    sources = _threshold_sources(root, config.coverage, args.target)

    seed = args.seed
    if seed is None and config.random_order:
        seed = secrets.randbits(64)
    snapshot, snapshot_error = _snapshot(root, args.target)
    environment = environment_signature(config.workers) if snapshot is not None else ""
    selection = _initial_selection(args, config.coverage, snapshot, snapshot_error)
    discovery, discovery_output, execution, coverage, selection = _execute(
        root, args.target, config.workers, seed, snapshot, environment, selection
    )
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
        selection,
        args.all or (snapshot is not None and selection.mode == "full"),
    )
    return _finish_run(run, discovery, coverage, snapshot, environment, config.coverage, sources)


def _threshold_sources(
    root: pathlib.Path, settings: CoverageThresholds | None, target: str | None
) -> dict[str, str] | str:
    """
    Capture source digests before an untargeted coverage-threshold run.
    """
    if settings is None or target is not None:
        return "run without a Target to check project coverage"
    try:
        return source_digests(root, settings.source)
    except (OSError, ValueError, RuntimeError) as exc:
        return str(exc)


def _initial_selection(
    args: argparse.Namespace,
    thresholds: CoverageThresholds | None,
    snapshot: GitSnapshot | None,
    snapshot_error: str,
) -> Selection | None:
    """
    Resolve explicit run scopes before attempting automatic affected-test selection.
    """
    if args.target is not None:
        return Selection("target", "explicit Target")
    if args.all:
        return Selection("full", "--all")
    if thresholds is not None:
        return Selection("full", "coverage minimums require a full run")
    if snapshot is None:
        return Selection("full", snapshot_error)
    return None


def _execute(
    root: pathlib.Path,
    target: str | None,
    workers: WorkerCount | None,
    seed: int | None,
    snapshot: GitSnapshot | None,
    environment: str,
    selection: Selection | None,
) -> tuple[Discovery, CapturedOutput, ExecutionResult, RunCoverage, Selection]:
    """
    Collect Test Cases and measure serial or parallel execution.
    """
    collector = CoverageCollector(root, target)
    cache = fresh_import_cache() if snapshot is not None else contextlib.nullcontext()
    with prepend_import_path(root), cache:
        with collector.collect():
            with capture_output() as discovery_output:
                discovery = discover(root, target)
            collector.switch("runner")
            if selection is None:
                assert snapshot is not None
                selection = _automatic_selection(root, discovery, snapshot, environment, collector.reason)
            assigned = discovery
            if selection.mode == "selected":
                assigned = dataclasses.replace(
                    discovery,
                    tests=[test for test in discovery.tests if test.id in selection.included],
                )
            count = worker_count(workers, len(assigned.tests))
            if count <= 1:
                execution = run_tests(assigned.tests, seed, collector.case)
        if count > 1:
            coverage = collector.result(count, [], "parent")
            execution = run_parallel(root, target, assigned, seed, count, coverage)
        else:
            coverage = collector.result(count, assigned.tests)

    return discovery, discovery_output, execution, coverage, selection


def _finish_run(
    run: RunResult,
    discovery: Discovery,
    coverage: RunCoverage,
    snapshot: GitSnapshot | None,
    environment: str,
    thresholds: CoverageThresholds | None,
    sources: dict[str, str] | str,
) -> ExitCode:
    """
    Publish diagnostics, refresh a full-run baseline, and resolve the final exit code.
    """
    exit_code = _exit_code(run)
    try:
        paths = write_diagnostics(run, coverage)
    except OSError as exc:
        print(f"ERROR Could not write run diagnostics: {exc}", file=sys.stderr)
        if exit_code == ExitCode.SUCCESS:
            return ExitCode.DISCOVERY_ERROR
        paths = TracePaths()
    if run.selection is not None and run.selection.mode == "full" and snapshot is not None:
        _refresh_baseline(run, discovery, coverage, snapshot, environment, exit_code)
    report(run, paths)
    if thresholds is not None:
        return _threshold_exit_code(run.root, thresholds, sources, coverage, exit_code)
    return exit_code


def _snapshot(root: pathlib.Path, target: str | None) -> tuple[GitSnapshot | None, str]:
    """
    Read Git state for untargeted runs and retain any reason it is unavailable.
    """
    if target is not None:
        return None, ""
    try:
        return read_git_snapshot(root), ""
    except SnapshotError as exc:
        return None, str(exc)


def _automatic_selection(
    root: pathlib.Path,
    discovery: Discovery,
    snapshot: GitSnapshot,
    environment: str,
    coverage_error: str | None,
) -> Selection:
    """
    Select affected Test Cases when Discovery and the Git snapshot support it.
    """
    if discovery.errors or not discovery.tests:
        return Selection("full", "Discovery did not collect a complete suite")
    if coverage_error:
        return Selection("full", "coverage is unavailable in the current run")
    try:
        baseline = load_baseline(root)
    except ValueError as exc:
        return Selection("full", str(exc))
    selection = select(root, snapshot, baseline, environment, discovery.tests)
    if selection.mode == "selected" and snapshot != _snapshot(root, None)[0]:
        return Selection("full", "Git-visible files changed during Discovery")
    return selection


def _refresh_baseline(
    run: RunResult,
    discovery: Discovery,
    coverage: RunCoverage,
    snapshot: GitSnapshot,
    environment: str,
    exit_code: ExitCode,
) -> None:
    """
    Publish a usable full-run baseline or discard the previous baseline.
    """
    baseline = None
    stable_source = exit_code == ExitCode.SUCCESS and snapshot == _snapshot(run.root, None)[0]
    if stable_source and environment == environment_signature(run.workers):
        baseline = build_baseline(run.root, snapshot, environment, discovery.tests, run.tests, coverage)
    try:
        save_baseline(run.root, baseline)
    except OSError as exc:
        print(f"WARNING Could not update the full-run baseline: {exc}", file=sys.stderr)


def _parse_workers(value: str) -> WorkerCount:
    """
    Accept the automatic setting or a non-negative worker count from the CLI.
    """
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
    """
    Map discovery errors, failures, and empty runs to their CLI status.
    """
    if run.discovery_errors:
        return ExitCode.DISCOVERY_ERROR
    if any(result.failure is not None for result in run.tests):
        return ExitCode.TEST_FAILURE
    if not run.tests and (run.selection is None or run.selection.mode != "selected"):
        return ExitCode.NO_TESTS
    return ExitCode.SUCCESS


def _threshold_exit_code(
    root: pathlib.Path,
    settings: CoverageThresholds,
    sources: dict[str, str] | str,
    coverage: RunCoverage,
    exit_code: ExitCode,
) -> ExitCode:
    """
    Evaluate coverage thresholds while preserving any earlier failure code.
    """
    reason = coverage.unavailable or coverage.partial_reason
    if exit_code != ExitCode.SUCCESS:
        reason = reason or "a successful run with Test Cases is required"
    if isinstance(sources, str):
        return _threshold_error(reason or sources, exit_code)
    if reason:
        return _threshold_error(reason, exit_code)

    try:
        missed = unmet_thresholds(root, settings, sources, coverage)
    except (CoverageException, OSError, RuntimeError, ValueError) as exc:
        return _threshold_error(str(exc), exit_code)
    for message in missed:
        print(f"ERROR {message}", file=sys.stderr)
    return ExitCode.TEST_FAILURE if missed else exit_code


def _threshold_error(reason: str, exit_code: ExitCode) -> ExitCode:
    """
    Report unavailable thresholds without masking an earlier failure.
    """
    print(f"ERROR Coverage thresholds could not be evaluated: {reason}", file=sys.stderr)
    return ExitCode.DISCOVERY_ERROR if exit_code == ExitCode.SUCCESS else exit_code
