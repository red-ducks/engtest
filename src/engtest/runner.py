"""
Execute a configured test run and publish its results after progress output ends.
"""

from __future__ import annotations

import dataclasses
import pathlib
import secrets
import sys
import time

from coverage.exceptions import CoverageException

from engtest.capture import CapturedOutput, capture_output
from engtest.configuration import Configuration, CoverageThresholds, WorkerCount
from engtest.coverage_artifact import RunCoverage
from engtest.coverage_snapshot import (
    Snapshot,
    initial_digests,
    load_snapshot,
    refresh_selection,
    unchanged_cases,
    update_snapshot,
)
from engtest.coverage_thresholds import source_digests, unmet_thresholds
from engtest.diagnostics import TracePaths, write_diagnostics
from engtest.discovery import Discovery, discover
from engtest.execution import ExecutionOptions, ExecutionResult, RunResult, run_tests
from engtest.exit_code import ExitCode
from engtest.git_snapshot import GitSnapshot, SnapshotError, read_git_snapshot
from engtest.line_coverage import CoverageCollector, tracing_active
from engtest.module_loading import fresh_import_cache, prepend_import_path
from engtest.parallel import run_parallel
from engtest.progress import Progress
from engtest.reporting import report
from engtest.selection import Selection, select
from engtest.selection_baseline import (
    Baseline,
    ProjectState,
    build_baseline,
    environment_signature,
    load_baseline,
    save_baseline,
    testdata_signature,
)
from engtest.worker_plan import plan_workers


@dataclasses.dataclass(frozen=True)
class RunScope:
    target: str | None
    full: bool
    suite_override: str | None
    suites: tuple[str, ...]
    directories: tuple[pathlib.Path, ...]
    start: float


@dataclasses.dataclass(frozen=True)
class _RunObservations:
    """
    Discovery, execution and coverage evidence for one run.
    """

    discovery: Discovery
    output: CapturedOutput
    execution: ExecutionResult
    coverage: RunCoverage
    selection: Selection
    previous: Snapshot | None


@dataclasses.dataclass(frozen=True)
class CompletedRun:
    """
    Keep the observations and inputs needed to publish a completed test run.
    """

    run: RunResult
    observations: _RunObservations
    project: ProjectState | None
    thresholds: CoverageThresholds | None
    sources: dict[str, str] | str


def run_configured(
    root: pathlib.Path, scope: RunScope, seed: int | None, config: Configuration, progress: Progress | None
) -> CompletedRun:
    """
    Run the resolved scope and retain the inputs for diagnostics.
    """
    thresholds = None if scope.suites else config.coverage
    sources = _threshold_sources(root, thresholds, scope.target)

    if seed is None and config.random_order:
        seed = secrets.randbits(64)
    snapshot, snapshot_error = _snapshot(root, scope.target)
    selection = _initial_selection(scope, thresholds, snapshot, snapshot_error)
    project, reused = _prepare_project(root, snapshot, scope, config.workers, selection)
    initial_testdata = None if reused else testdata_signature(root, snapshot)
    options = ExecutionOptions(root, seed, progress)
    observations = reused or _execute(options, scope, config.workers, project, selection)
    coverage, selection = observations.coverage, observations.selection
    coverage.initial_testdata = initial_testdata
    if scope.suites and selection.mode == "full":
        selection = dataclasses.replace(selection, mode="suite")
    run = RunResult(
        root=root,
        target=scope.target,
        seed=seed,
        duration=time.perf_counter() - scope.start,
        tests=observations.execution.tests,
        discovery_errors=observations.discovery.errors + observations.execution.discovery_errors,
        discovery_output=observations.output,
        workers=config.workers,
        selection=selection,
        replay_all=scope.full or (snapshot is not None and selection.mode == "full"),
        suites=scope.suites,
        suite_override=scope.suite_override,
    )
    return CompletedRun(run, observations, project, config.coverage, sources)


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
    scope: RunScope,
    thresholds: CoverageThresholds | None,
    snapshot: GitSnapshot | None,
    snapshot_error: str,
) -> Selection | None:
    """
    Resolve explicit run scopes before attempting automatic affected-test selection.
    """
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


def _prepare_project(
    root: pathlib.Path,
    snapshot: GitSnapshot | None,
    scope: RunScope,
    workers: WorkerCount | None,
    selection: Selection | None,
) -> tuple[ProjectState | None, _RunObservations | None]:
    """
    Capture project inputs and reuse Discovery only while the environment stays stable.
    """
    if snapshot is None:
        return None, None
    project = ProjectState(root, snapshot, environment_signature(workers))
    if selection is not None:
        return project, None
    reused = _reuse_discovery(project, scope)
    if reused and project.environment != (current := environment_signature(workers)):
        return dataclasses.replace(project, environment=current), None
    return project, reused


def _reuse_discovery(project: ProjectState, scope: RunScope) -> _RunObservations | None:
    """
    Leave no fresh observations when an automatic run can skip all Test Cases.
    """
    root = project.root
    if tracing_active():
        return None
    try:
        baseline, saved = _selection_evidence(root, bool(scope.suites))
    except ValueError:
        return None
    ids = unchanged_cases(project, scope.suites, scope.directories, baseline, saved)
    if not ids or project.files != _snapshot(root, None)[0]:
        return None
    assert saved is not None
    selection = Selection("selected", "unchanged inputs and complete saved coverage", skipped=len(ids))
    discovery = Discovery(reused_ids=ids, suite_scoped=bool(scope.suites))
    return _RunObservations(
        discovery=discovery,
        output=CapturedOutput(),
        execution=ExecutionResult([], []),
        coverage=RunCoverage([str(root)], 0),
        selection=selection,
        previous=saved,
    )


def _execute(
    options: ExecutionOptions,
    scope: RunScope,
    workers: WorkerCount | None,
    project: ProjectState | None,
    selection: Selection | None,
) -> _RunObservations:
    """
    Collect Test Cases and measure serial or parallel execution.
    """
    root, progress = options.root, options.progress
    collector = CoverageCollector(root, scope.target)
    digests = initial_digests(collector.roots, project.files if project else None)
    with prepend_import_path(root), fresh_import_cache():
        with collector.collect():
            discovery, discovery_output, selection, previous = _discover_and_select(
                options, scope, collector, project, selection
            )
            assigned = _assigned_cases(discovery, selection)
            plan = plan_workers(root, workers, assigned.tests, full=scope.full)
            if progress is not None and assigned.tests:
                progress(0, len(assigned.tests))
            if plan.count <= 1:
                execution = run_tests(assigned.tests, options.seed, collector.case, progress)
        if plan.count > 1:
            coverage = collector.result(plan.count, [], "parent")
            execution = run_parallel(options, scope.target, assigned, plan, coverage)
        else:
            coverage = collector.result(plan.count, assigned.tests)

    coverage.initial_digests = digests
    return _RunObservations(discovery, discovery_output, execution, coverage, selection=selection, previous=previous)


def _discover_and_select(
    options: ExecutionOptions,
    scope: RunScope,
    collector: CoverageCollector,
    project: ProjectState | None,
    selection: Selection | None,
) -> tuple[Discovery, CapturedOutput, Selection, Snapshot | None]:
    """
    Capture Discovery output and resolve automatic selection under runner coverage.
    """
    root = options.root
    with capture_output() as output:
        discovery = discover(root, scope.target, directories=scope.directories, suite_scoped=bool(scope.suites))
    collector.switch("runner")
    if selection is not None:
        return discovery, output, selection, None
    assert project is not None
    selection, previous = _automatic_selection(project, discovery, collector.reason)
    return discovery, output, selection, previous


def _assigned_cases(discovery: Discovery, selection: Selection) -> Discovery:
    """
    Restrict execution and the progress total to the selected Test Cases.
    """
    if selection.mode != "selected":
        return discovery
    return dataclasses.replace(discovery, tests=[test for test in discovery.tests if test.id in selection.included])


def finish_run(result: CompletedRun) -> ExitCode:
    """
    Publish diagnostics, refresh a full-run baseline, and resolve the final exit code.
    """
    observations, project = result.observations, result.project
    if observations.coverage.unavailable:
        print(f"WARNING Coverage uncollected: {observations.coverage.unavailable}", file=sys.stderr)
    run = result.run
    exit_code = _exit_code(run)
    coverage, discovery = observations.coverage, observations.discovery
    inputs = _coverage_inputs(run, observations, project, exit_code)
    try:
        paths = write_diagnostics(run, coverage)
        ids = discovery.reused_ids or {case.id for case in discovery.tests}
        update_snapshot(run, coverage, ids, observations.previous, inputs)
    except OSError as exc:
        print(f"ERROR Could not write run diagnostics: {exc}", file=sys.stderr)
        if exit_code == ExitCode.SUCCESS:
            return ExitCode.DISCOVERY_ERROR
        paths = TracePaths()
    full_run = not run.suites and run.selection is not None and run.selection.mode == "full"
    if full_run and project is not None:
        _save_baseline(run.root, inputs)
    report(run, paths)
    return _check_thresholds(result, exit_code)


def _check_thresholds(result: CompletedRun, exit_code: ExitCode) -> ExitCode:
    """
    Check configured coverage minimums only for project-wide runs.
    """
    if result.thresholds is None:
        return exit_code
    if result.run.suites:
        print("Project coverage minimums skipped for named suites. Run engtest --all to check them.")
        return exit_code
    return _threshold_exit_code(
        result.run.root, result.thresholds, result.sources, result.observations.coverage, exit_code
    )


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


def _selection_evidence(root: pathlib.Path, suite_scoped: bool) -> tuple[Baseline, Snapshot | None]:
    """
    Use the defaults' own observations once available, or seed them from the project.
    """
    previous = load_snapshot(root, verify_source=False, scope="default") if suite_scoped else None
    if previous is None:
        return load_baseline(root), load_snapshot(root, verify_source=False)
    if previous.incomplete or previous.inputs is None:
        raise ValueError("the default suites have no complete input evidence")
    return previous.inputs, previous


def _automatic_selection(
    project: ProjectState,
    discovery: Discovery,
    coverage_error: str | None,
) -> tuple[Selection, Snapshot | None]:
    """
    Select affected Test Cases when Discovery and the Git snapshot support it.
    """
    if discovery.errors or not discovery.tests:
        return Selection("full", "Discovery did not collect a complete suite"), None
    if coverage_error:
        return Selection("full", "coverage is unavailable in the current run"), None
    try:
        baseline, previous = _selection_evidence(project.root, discovery.suite_scoped)
    except ValueError as exc:
        return Selection("full", str(exc)), None
    selection = select(project, baseline, discovery.tests)
    if selection.mode == "full":
        return selection, None
    selection = refresh_selection(project, discovery.tests, selection, previous, suite_scoped=discovery.suite_scoped)
    if selection.mode == "selected" and project.files != _snapshot(project.root, None)[0]:
        return Selection("full", "Git-visible files changed during Discovery"), None
    return selection, previous if selection.mode == "selected" else None


def _coverage_inputs(
    run: RunResult,
    observations: _RunObservations,
    project: ProjectState | None,
    exit_code: ExitCode,
) -> Baseline | None:
    """
    Establish inputs for fresh coverage only if they remained stable during the run.
    """
    previous = observations.previous
    if project is None or exit_code != ExitCode.SUCCESS:
        return None
    if not run.tests and previous is not None and previous.suites == run.suites:
        return None
    if project.files != _snapshot(run.root, None)[0] or project.environment != environment_signature(run.workers):
        return None
    return build_baseline(
        project,
        observations.discovery.tests,
        run.tests,
        observations.coverage,
        previous=previous.inputs if previous else None,
    )


def _save_baseline(root: pathlib.Path, baseline: Baseline | None) -> None:
    """
    Publish a usable full-run baseline or discard the previous baseline.
    """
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
