"""
Command-line entry point for engtest.
"""

from __future__ import annotations

import dataclasses
import enum
import pathlib
import sys
import time
from typing import TYPE_CHECKING

from engtest.configuration import Configuration, CoverageThresholds, WorkerCount, load_configuration
from engtest.progress import Progress, run_progress
from engtest.reporting import report

if TYPE_CHECKING:
    from engtest.capture import CapturedOutput
    from engtest.coverage_artifact import RunCoverage
    from engtest.coverage_snapshot import Snapshot
    from engtest.discovery import Discovery
    from engtest.execution import ExecutionResult, RunResult
    from engtest.git_snapshot import GitSnapshot
    from engtest.selection import Selection
    from engtest.selection_baseline import Baseline


class ExitCode(enum.IntEnum):
    """
    Process exit codes for a completed run.

    The CLI also uses code 2 for invalid command-line arguments.
    """

    SUCCESS = 0
    TEST_FAILURE = 1
    DISCOVERY_ERROR = 2
    NO_TESTS = 5


@dataclasses.dataclass(frozen=True)
class _RunScope:
    target: str | None
    full: bool
    suite_override: str | None
    suites: tuple[str, ...]
    directories: tuple[pathlib.Path, ...]


def main() -> ExitCode:
    """
    Start common runs directly. Leave other forms and usage errors to Cyclopts.
    """
    options = _simple_options(sys.argv[1:])
    if options is not None:
        full, seed, workers = options
        return _run_tests(None, full, None, seed, workers)

    from engtest._commands import dispatch

    return dispatch()


def _simple_options(args: list[str]) -> tuple[bool, int | None, WorkerCount | None] | None:
    """
    Recognize unambiguous run flags once each, without interpreting Targets or commands.
    """
    full = False
    seed = None
    workers: WorkerCount | None = None
    while args:
        match args:
            case ["--all", *rest] if not full:
                full = True
            case ["--seed", value, *rest] if seed is None and _decimal(value):
                seed = int(value)
            case ["-n" | "--workers", "auto", *rest] if workers is None:
                workers = "auto"
            case ["-n" | "--workers", value, *rest] if workers is None and _decimal(value):
                workers = int(value)
            case _:
                return None
        args = rest
    return full, seed, workers


def _decimal(value: str) -> bool:
    """
    Leave values that might exceed Python's integer conversion limit to Cyclopts.
    """
    limit = sys.get_int_max_str_digits()
    return (limit == 0 or len(value) <= limit) and value.isdecimal()


def _run_tests(
    target: str | None, full: bool, suite: str | None, seed: int | None, workers: WorkerCount | None
) -> ExitCode:
    """
    Apply project settings, execute the selected tests and publish diagnostics.
    """
    if not __debug__:
        print("Python optimization disables assert statements", file=sys.stderr)
        return ExitCode.DISCOVERY_ERROR

    start = time.perf_counter()
    root = pathlib.Path.cwd()
    config_path = root / "pyproject.toml"
    try:
        config = load_configuration(config_path, workers_override=workers)
        suites = config.default_suites if target is None and not full else ()
        if suite is not None:
            suites = (suite,)
        directories = config.suite_directories(suites or tuple(config.suites))
    except (OSError, TypeError, ValueError) as exc:
        print(f"{config_path}: {exc}", file=sys.stderr)
        return ExitCode.DISCOVERY_ERROR
    if not suites:
        directories = (root, *directories)
    return _run_configured(root, _RunScope(target, full, suite, suites, directories), seed, config, start)


def _run_configured(
    root: pathlib.Path, scope: _RunScope, seed: int | None, config: Configuration, start: float
) -> ExitCode:
    """
    Run the resolved scope and save its diagnostics.
    """
    with run_progress() as progress:
        import secrets

        from engtest.execution import RunResult
        from engtest.selection_baseline import environment_signature, testdata_signature

        thresholds = None if scope.suites else config.coverage
        sources = _threshold_sources(root, thresholds, scope.target)

        if seed is None and config.random_order:
            seed = secrets.randbits(64)
        snapshot, snapshot_error = _snapshot(root, scope.target)
        environment = environment_signature(config.workers) if snapshot is not None else ""
        selection = _initial_selection(scope, thresholds, snapshot, snapshot_error)
        reused = None
        if selection is None and snapshot is not None:
            reused = _reuse_discovery(root, scope, snapshot, environment)
        if reused and environment != (current := environment_signature(config.workers)):
            reused = None
            environment = current
        initial_testdata = None if reused else testdata_signature(root, snapshot)
        discovery, discovery_output, execution, coverage, selection, previous = reused or _execute(
            root, scope, config.workers, seed, snapshot, environment, selection, progress
        )
    coverage.initial_testdata = initial_testdata
    if scope.suites and selection.mode == "full":
        selection = dataclasses.replace(selection, mode="suite")
    if coverage.unavailable:
        print(f"WARNING Coverage uncollected: {coverage.unavailable}", file=sys.stderr)
    run = RunResult(
        root,
        scope.target,
        seed,
        time.perf_counter() - start,
        execution.tests,
        discovery.errors + execution.discovery_errors,
        discovery_output,
        config.workers,
        selection,
        scope.full or (snapshot is not None and selection.mode == "full"),
        suites=scope.suites,
        suite_override=scope.suite_override,
    )
    return _finish_run(run, discovery, coverage, snapshot, environment, config.coverage, sources, previous)


def _threshold_sources(
    root: pathlib.Path, settings: CoverageThresholds | None, target: str | None
) -> dict[str, str] | str:
    """
    Capture source digests before an untargeted coverage-threshold run.
    """
    if settings is None or target is not None:
        return "run without a Target to check project coverage"
    from engtest.coverage_thresholds import source_digests

    try:
        return source_digests(root, settings.source)
    except (OSError, ValueError, RuntimeError) as exc:
        return str(exc)


def _initial_selection(
    scope: _RunScope,
    thresholds: CoverageThresholds | None,
    snapshot: GitSnapshot | None,
    snapshot_error: str,
) -> Selection | None:
    """
    Resolve explicit run scopes before attempting automatic affected-test selection.
    """
    from engtest.selection import Selection

    if scope.target is not None:
        return Selection("target", "explicit Target")
    if scope.full:
        return Selection("full", "--all")
    if scope.suite_override is not None:
        return Selection("suite", "explicit --suite")
    if thresholds is not None:
        return Selection("full", "coverage minimums require a full run")
    if snapshot is None:
        return Selection("full", snapshot_error)
    return None


def _reuse_discovery(
    root: pathlib.Path, scope: _RunScope, snapshot: GitSnapshot, environment: str
) -> tuple[Discovery, CapturedOutput, ExecutionResult, RunCoverage, Selection, None] | None:
    """
    Leave no fresh observations when an automatic run can skip all Test Cases.
    """
    from engtest.capture import CapturedOutput
    from engtest.coverage_artifact import RunCoverage
    from engtest.coverage_snapshot import cached_case_count, unchanged_cases
    from engtest.discovery import Discovery
    from engtest.execution import ExecutionResult
    from engtest.selection import Selection
    from engtest.tracing import tracing_active

    if tracing_active():
        return None
    count = cached_case_count(root, snapshot, environment, scope.suites, scope.directories)
    if not count:
        try:
            baseline, saved = _selection_evidence(root, bool(scope.suites))
        except ValueError:
            return None
        count = len(unchanged_cases(root, snapshot, environment, scope.suites, scope.directories, baseline, saved))
    if not count or snapshot != _snapshot(root, None)[0]:
        return None
    selection = Selection("selected", "unchanged inputs and complete saved coverage", skipped=count)
    discovery = Discovery(reused=True, suite_scoped=bool(scope.suites))
    return discovery, CapturedOutput(), ExecutionResult([], []), RunCoverage([str(root)], 0), selection, None


def _execute(
    root: pathlib.Path,
    scope: _RunScope,
    workers: WorkerCount | None,
    seed: int | None,
    snapshot: GitSnapshot | None,
    environment: str,
    selection: Selection | None,
    progress: Progress | None,
) -> tuple[Discovery, CapturedOutput, ExecutionResult, RunCoverage, Selection, Snapshot | None]:
    """
    Collect Test Cases and measure serial or parallel execution.
    """
    from engtest.capture import capture_output
    from engtest.coverage_snapshot import initial_digests
    from engtest.discovery import discover
    from engtest.execution import run_tests
    from engtest.line_coverage import CoverageCollector
    from engtest.module_loading import fresh_import_cache, prepend_import_path
    from engtest.parallel import run_parallel
    from engtest.worker_plan import plan_workers

    collector = CoverageCollector(root, scope.target)
    digests = initial_digests(collector.roots, snapshot)
    previous = None
    with prepend_import_path(root), fresh_import_cache():
        with collector.collect():
            with capture_output() as discovery_output:
                discovery = discover(root, scope.target, directories=scope.directories, suite_scoped=bool(scope.suites))
            collector.switch("runner")
            if selection is None:
                assert snapshot is not None
                selection, previous = _automatic_selection(
                    root, discovery, snapshot, environment, collector.reason, suite_scoped=bool(scope.suites)
                )
            assigned = _assigned_cases(discovery, selection)
            plan = plan_workers(root, workers, assigned.tests, full=scope.full)
            if progress is not None and assigned.tests:
                progress(0, len(assigned.tests))
            if plan.count <= 1:
                execution = run_tests(assigned.tests, seed, collector.case, progress)
        if plan.count > 1:
            coverage = collector.result(plan.count, [], "parent")
            execution = run_parallel(root, scope.target, assigned, seed, plan, coverage, progress)
        else:
            coverage = collector.result(plan.count, assigned.tests)

    coverage.initial_digests = digests
    return discovery, discovery_output, execution, coverage, selection, previous


def _assigned_cases(discovery: Discovery, selection: Selection) -> Discovery:
    """
    Restrict execution and the progress total to the selected Test Cases.
    """
    if selection.mode != "selected":
        return discovery
    return dataclasses.replace(discovery, tests=[test for test in discovery.tests if test.id in selection.included])


def _finish_run(
    run: RunResult,
    discovery: Discovery,
    coverage: RunCoverage,
    snapshot: GitSnapshot | None,
    environment: str,
    thresholds: CoverageThresholds | None,
    sources: dict[str, str] | str,
    previous: Snapshot | None,
) -> ExitCode:
    """
    Publish diagnostics, refresh a full-run baseline, and resolve the final exit code.
    """
    from engtest.coverage_snapshot import activate_scope, update_snapshot
    from engtest.diagnostics import TracePaths, write_diagnostics

    exit_code = _exit_code(run)
    inputs = _coverage_inputs(run, discovery, coverage, snapshot, environment, exit_code, previous)
    try:
        paths = write_diagnostics(run, coverage)
        if discovery.reused:
            activate_scope(run.root, "default" if run.suites else "project")
        else:
            update_snapshot(run, coverage, {case.id for case in discovery.tests}, previous, inputs)
    except OSError as exc:
        print(f"ERROR Could not write run diagnostics: {exc}", file=sys.stderr)
        if exit_code == ExitCode.SUCCESS:
            return ExitCode.DISCOVERY_ERROR
        paths = TracePaths()
    if not run.suites and run.selection is not None and run.selection.mode == "full" and snapshot is not None:
        _save_baseline(run.root, inputs)
    report(run, paths)
    if thresholds is not None:
        if run.suites:
            print("Project coverage minimums skipped for named suites. Run engtest --all to check them.")
            return exit_code
        return _threshold_exit_code(run.root, thresholds, sources, coverage, exit_code)
    return exit_code


def _snapshot(root: pathlib.Path, target: str | None) -> tuple[GitSnapshot | None, str]:
    """
    Read Git state for untargeted runs and retain any reason it is unavailable.
    """
    if target is not None:
        return None, ""
    from engtest.git_snapshot import SnapshotError, read_git_snapshot

    try:
        return read_git_snapshot(root), ""
    except SnapshotError as exc:
        return None, str(exc)


def _selection_evidence(root: pathlib.Path, suite_scoped: bool) -> tuple[Baseline, Snapshot | None]:
    """
    Use the defaults' own observations once available, or seed them from the project.
    """
    from engtest.coverage_snapshot import load_snapshot
    from engtest.selection_baseline import load_baseline

    previous = load_snapshot(root, verify_source=False, scope="default") if suite_scoped else None
    if previous is None:
        return load_baseline(root), load_snapshot(root, verify_source=False)
    if previous.incomplete or previous.inputs is None:
        raise ValueError("the default suites have no complete input evidence")
    return previous.inputs, previous


def _automatic_selection(
    root: pathlib.Path,
    discovery: Discovery,
    snapshot: GitSnapshot,
    environment: str,
    coverage_error: str | None,
    *,
    suite_scoped: bool,
) -> tuple[Selection, Snapshot | None]:
    """
    Select affected Test Cases when Discovery and the Git snapshot support it.
    """
    from engtest.coverage_snapshot import refresh_selection
    from engtest.selection import Selection, select

    if discovery.errors or not discovery.tests:
        return Selection("full", "Discovery did not collect a complete suite"), None
    if coverage_error:
        return Selection("full", "coverage is unavailable in the current run"), None
    try:
        baseline, previous = _selection_evidence(root, suite_scoped)
    except ValueError as exc:
        return Selection("full", str(exc)), None
    selection = select(root, snapshot, baseline, environment, discovery.tests)
    if selection.mode == "full":
        return selection, None
    selection = refresh_selection(
        root, snapshot, environment, discovery.tests, selection, previous, suite_scoped=suite_scoped
    )
    if selection.mode == "selected" and snapshot != _snapshot(root, None)[0]:
        return Selection("full", "Git-visible files changed during Discovery"), None
    return selection, previous if selection.mode == "selected" else None


def _coverage_inputs(
    run: RunResult,
    discovery: Discovery,
    coverage: RunCoverage,
    snapshot: GitSnapshot | None,
    environment: str,
    exit_code: ExitCode,
    previous: Snapshot | None,
) -> Baseline | None:
    """
    Establish inputs for fresh coverage only if they remained stable during the run.
    """
    from engtest.selection_baseline import build_baseline, environment_signature

    if discovery.reused or snapshot is None or exit_code != ExitCode.SUCCESS:
        return None
    if not run.tests and previous is not None and previous.suites == run.suites:
        return None
    if snapshot != _snapshot(run.root, None)[0] or environment != environment_signature(run.workers):
        return None
    return build_baseline(
        run.root,
        snapshot,
        environment,
        discovery.tests,
        run.tests,
        coverage,
        previous=previous.inputs if previous else None,
    )


def _save_baseline(root: pathlib.Path, baseline: Baseline | None) -> None:
    """
    Publish a usable full-run baseline or discard the previous baseline.
    """
    from engtest.selection_baseline import save_baseline

    try:
        save_baseline(root, baseline)
    except OSError as exc:
        print(f"WARNING Could not update the full-run baseline: {exc}", file=sys.stderr)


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

    from coverage.exceptions import CoverageException

    from engtest.coverage_thresholds import unmet_thresholds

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
