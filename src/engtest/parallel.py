"""
Execute collected test cases in separate Python processes.
"""

import atexit
import contextlib
import dataclasses
import functools
import multiprocessing
import os
import pathlib
import sys
from collections import deque
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from engtest.capture import capture_output
from engtest.coverage_artifact import RunCoverage, source_label
from engtest.discovery import Discovery, DiscoveryError, Target, TestCase, collect_file
from engtest.execution import ExecutionOptions, ExecutionResult, TestResult, order_tests, record_result, run_test
from engtest.line_coverage import CoverageCollector
from engtest.worker_coverage import WorkerShards
from engtest.worker_plan import WorkerPlan

_WorkerResult = tuple[int, TestResult | DiscoveryError, RunCoverage | None]

_collector: CoverageCollector | None = None


def _start_worker_coverage(root: pathlib.Path, target: str | None, cache_prefix: str | None) -> None:
    """
    Start a process-local collector using the parent's import cache prefix.
    """
    global _collector
    sys.pycache_prefix = cache_prefix
    _collector = CoverageCollector(root, target)
    stack = contextlib.ExitStack()
    stack.enter_context(_collector.collect("runner"))
    atexit.register(stack.close)


def run_parallel(
    options: ExecutionOptions,
    target: str | None,
    discovery: Discovery,
    plan: WorkerPlan,
    coverage: RunCoverage | None = None,
) -> ExecutionResult:
    """
    Return completed test results and any discovery errors reported by workers.
    """
    ordered = order_tests(discovery.tests, options.seed)
    assigned = dataclasses.replace(discovery, tests=ordered)
    shards = WorkerShards(coverage) if coverage is not None else None
    initializer = (
        functools.partial(_start_worker_coverage, options.root, target, sys.pycache_prefix) if coverage else None
    )
    # A shared pool allows explicit counts to parallelize even a single file.
    sizes = [1] * plan.count if plan.by_file else [plan.count]
    with contextlib.ExitStack() as stack:
        pools = []
        for size in sizes:
            pool = ProcessPoolExecutor(
                max_workers=size, mp_context=multiprocessing.get_context("spawn"), initializer=initializer
            )
            stack.callback(pool.shutdown, cancel_futures=True)
            pools.append(pool)
        results, errors, worker_error = _collect_worker_results(pools, plan, options, assigned, shards)

    if worker_error is not None:
        errors.append(DiscoveryError(target or ".", f"Parallel workers failed: {worker_error}"))
    if coverage is not None and [r.id for r in results] != [t.id for t in ordered]:
        coverage.partial_reason = coverage.partial_reason or "Missing or mismatched worker Test Results"
    return ExecutionResult(results, errors)


def _collect_worker_results(
    pools: list[ProcessPoolExecutor],
    plan: WorkerPlan,
    options: ExecutionOptions,
    discovery: Discovery,
    shards: WorkerShards | None,
) -> tuple[list[TestResult], list[DiscoveryError], str | None]:
    """
    Collect worker results in dispatch order and checkpoint completed coverage.
    """
    results: list[TestResult] = []
    pending, worker_error = _dispatch(pools, plan, options, discovery)
    collection_errors: dict[str, DiscoveryError] = {}
    while pending:
        test, future = pending.popleft()
        try:
            result = future.result()
        except BrokenProcessPool as exc:
            worker_error = str(exc)
            continue
        outcome = _accept_worker_result(test, result, shards)
        if isinstance(outcome, DiscoveryError):
            collection_errors.setdefault(outcome.path, outcome)
        else:
            record_result(results, outcome, len(discovery.tests), options.progress)
    return results, list(collection_errors.values()), worker_error


def _accept_worker_result(
    test: TestCase, result: _WorkerResult, shards: WorkerShards | None
) -> TestResult | DiscoveryError:
    """
    Checkpoint worker coverage before reporting the outcome.
    """
    pid, outcome, part = result
    if shards is not None:
        shards.accept(pid, test if isinstance(outcome, TestResult) else None, part)
    return outcome


def _dispatch(
    pools: list[ProcessPoolExecutor], plan: WorkerPlan, options: ExecutionOptions, discovery: Discovery
) -> tuple[deque[tuple[TestCase, Future[_WorkerResult]]], str | None]:
    """
    Retain already submitted cases even if the pool fails during dispatch.
    """
    pending = deque()
    worker_error = None
    try:
        for test in discovery.tests:
            assert test.path is not None
            pool = pools[plan.by_file.get(test.path, 0)]
            future = pool.submit(
                _run_worker_test,
                root=options.root,
                path=test.path,
                test_id=test.id,
                target=discovery.target,
                suite_scoped=discovery.suite_scoped,
            )
            pending.append((test, future))
    except (BrokenProcessPool, OSError) as exc:
        worker_error = str(exc)

    return pending, worker_error


def _run_worker_test(
    root: pathlib.Path,
    path: pathlib.Path,
    test_id: str,
    target: Target,
    suite_scoped: bool,
) -> _WorkerResult:
    """
    Recreate and run one assigned Test Case, then drain its worker coverage.
    """
    pid = os.getpid()
    tests, errors = _collect_worker_file(root, path, target, suite_scoped)
    test = tests.get(test_id)
    outcome: TestResult | DiscoveryError
    if test is not None:
        outcome = run_test(test, _collector.case if _collector else None)
    else:
        outcome = (
            errors.get(test_id)
            or errors.get(source_label(root, path))
            or DiscoveryError(test_id, "Test case was not collected by a parallel worker")
        )
    part = _collector.result(1, [], f"worker-{pid}", drain=True) if _collector else None
    return pid, outcome, part


@functools.cache
def _collect_worker_file(
    root: pathlib.Path, path: pathlib.Path, target: Target, suite_scoped: bool
) -> tuple[dict[str, TestCase], dict[str, DiscoveryError]]:
    """
    Collect the assigned Test File in the worker's Discovery coverage context.
    """
    # Recreate functions and parameter values locally. A worker only imports
    # files containing cases it is assigned, and only once per file.
    discovery = Discovery(target=target, suite_scoped=suite_scoped)
    if _collector:
        _collector.switch("worker-discovery")
    with capture_output():
        collect_file(root, path, discovery)
    if _collector:
        _collector.switch("runner")
    return (
        {test.id: test for test in discovery.tests},
        {error.path: error for error in discovery.errors},
    )
