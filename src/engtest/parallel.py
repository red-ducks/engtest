"""
Execute collected test cases in separate Python processes.
"""

import functools
import multiprocessing
import os
import pathlib
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from engtest.capture import capture_output
from engtest.configuration import WorkerCount
from engtest.discovery import Discovery, DiscoveryError, TestCase, collect_file
from engtest.execution import ExecutionResult, TestResult, order_tests, run_test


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
) -> ExecutionResult:
    """
    Return completed test results and any discovery errors reported by workers.
    """
    ordered = order_tests(discovery.tests, seed)
    function_target = (target or "").partition("::")[2]
    results = []
    pool = ProcessPoolExecutor(
        max_workers=workers, mp_context=multiprocessing.get_context("spawn")
    )
    try:
        pending = []
        worker_error = None
        try:
            for test in ordered:
                assert test.path is not None
                pending.append(
                    pool.submit(
                        _run_worker_test, root, test.path, test.id, function_target
                    )
                )
        except (BrokenProcessPool, OSError) as exc:
            worker_error = str(exc)

        collection_errors: dict[str, DiscoveryError] = {}
        for future in pending:
            try:
                outcome = future.result()
            except BrokenProcessPool as exc:
                worker_error = str(exc)
                continue
            if isinstance(outcome, DiscoveryError):
                collection_errors.setdefault(outcome.path, outcome)
            else:
                results.append(outcome)

        errors = list(collection_errors.values())
        if worker_error is not None:
            errors.append(
                DiscoveryError(
                    target or ".", f"Parallel workers failed: {worker_error}"
                )
            )
    finally:
        pool.shutdown(cancel_futures=True)
    return ExecutionResult(results, errors)


def _run_worker_test(
    root: pathlib.Path, path: pathlib.Path, test_id: str, function_target: str
) -> TestResult | DiscoveryError:
    tests, errors = _collect_worker_file(root, path, function_target)
    if test_id in tests:
        return run_test(tests[test_id])
    return errors.get(test_id) or next(
        (error for error in errors.values() if error.failure is not None),
        DiscoveryError(test_id, "Test case was not collected by a parallel worker"),
    )


@functools.cache
def _collect_worker_file(
    root: pathlib.Path, path: pathlib.Path, function_target: str
) -> tuple[dict[str, TestCase], dict[str, DiscoveryError]]:
    # Recreate functions and parameter values locally. A worker only imports
    # files containing cases it is assigned, and only once per file.
    discovery = Discovery()
    with capture_output():
        collect_file(root, path, discovery, function_target)
    return (
        {test.id: test for test in discovery.tests},
        {error.path: error for error in discovery.errors},
    )
