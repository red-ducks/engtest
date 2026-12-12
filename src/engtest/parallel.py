"""
Execute collected test cases in separate Python processes.
"""

import atexit
import contextlib
import functools
import multiprocessing
import os
import pathlib
import sys
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from engtest.capture import capture_output
from engtest.configuration import WorkerCount
from engtest.coverage_artifact import RunCoverage, source_label
from engtest.discovery import Discovery, DiscoveryError, Target, TestCase, collect_file
from engtest.execution import ExecutionResult, TestResult, order_tests, run_test
from engtest.line_coverage import CoverageCollector
from engtest.worker_coverage import WorkerShards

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


def worker_count(requested: WorkerCount | None, test_count: int) -> int:
    """
    Resolve the worker count without starting more processes than test cases.
    """
    if test_count < 2:
        return test_count
    if requested is None or requested == "auto":
        if hasattr(os, "process_cpu_count"):
            requested = os.process_cpu_count() or 1
        elif hasattr(os, "sched_getaffinity"):
            requested = len(os.sched_getaffinity(0)) or 1
        else:
            requested = os.cpu_count() or 1
    limit = min(test_count, 61) if os.name == "nt" else test_count
    return min(requested, limit)


def run_parallel(
    root: pathlib.Path,
    target: str | None,
    discovery: Discovery,
    seed: int | None,
    workers: int,
    coverage: RunCoverage | None = None,
) -> ExecutionResult:
    """
    Return completed test results and any discovery errors reported by workers.
    """
    ordered = order_tests(discovery.tests, seed)
    shards = WorkerShards(coverage) if coverage is not None else None
    pool = ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=functools.partial(_start_worker_coverage, root, target, sys.pycache_prefix)
        if coverage is not None
        else None,
    )
    try:
        results, errors, worker_error = _collect_worker_results(pool, root, discovery, ordered, shards)
    finally:
        pool.shutdown(cancel_futures=True)

    if worker_error is not None:
        errors.append(DiscoveryError(target or ".", f"Parallel workers failed: {worker_error}"))
    if coverage is not None and [r.id for r in results] != [t.id for t in ordered]:
        coverage.partial_reason = coverage.partial_reason or "Missing or mismatched worker Test Results"
    return ExecutionResult(results, errors)


def _collect_worker_results(
    pool: ProcessPoolExecutor,
    root: pathlib.Path,
    discovery: Discovery,
    ordered: list[TestCase],
    shards: WorkerShards | None,
) -> tuple[list[TestResult], list[DiscoveryError], str | None]:
    """
    Collect worker results in dispatch order and checkpoint completed coverage.
    """
    results: list[TestResult] = []
    pending = deque()
    worker_error = None
    try:
        for test in ordered:
            assert test.path is not None
            future = pool.submit(_run_worker_test, root, test.path, test.id, discovery.target, discovery.suite_scoped)
            pending.append((test, future))
    except (BrokenProcessPool, OSError) as exc:
        worker_error = str(exc)

    collection_errors: dict[str, DiscoveryError] = {}
    while pending:
        test, future = pending.popleft()
        try:
            pid, outcome, part = future.result()
        except BrokenProcessPool as exc:
            worker_error = str(exc)
            continue
        if shards is not None:
            shards.accept(pid, test if isinstance(outcome, TestResult) else None, part)
        if isinstance(outcome, DiscoveryError):
            collection_errors.setdefault(outcome.path, outcome)
        else:
            results.append(outcome)
    return results, list(collection_errors.values()), worker_error


def _run_worker_test(
    root: pathlib.Path,
    path: pathlib.Path,
    test_id: str,
    target: Target,
    suite_scoped: bool,
) -> tuple[int, TestResult | DiscoveryError, RunCoverage | None]:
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
