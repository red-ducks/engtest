"""
Choose execution concurrency for the selected Test Cases.
"""

import dataclasses
import json
import os
import pathlib
import tempfile

from engtest.configuration import WorkerCount
from engtest.discovery import TestCase
from engtest.execution import TestResult


@dataclasses.dataclass(frozen=True)
class WorkerPlan:
    count: int
    by_file: dict[pathlib.Path, int] = dataclasses.field(default_factory=dict)


def plan_workers(
    root: pathlib.Path, requested: WorkerCount | None, tests: list[TestCase], *, full: bool, cpus: int | None = None
) -> WorkerPlan:
    """
    Resolve the requested concurrency for this selection.
    """
    if len(tests) < 2:
        return WorkerPlan(len(tests))
    if isinstance(requested, int):
        limit = min(len(tests), 61) if os.name == "nt" else len(tests)
        return WorkerPlan(min(requested, limit))
    cpus = cpus or _available_cpus()
    if cpus <= 1:
        return WorkerPlan(1)
    timings = _timings(root)
    unknown = sum(test.id not in timings for test in tests)
    # A large first --all can fill four workers before any timings exist.
    estimate = 0.5 if full and unknown >= 64 else 0.0
    total_seconds = 0.0
    costs: dict[pathlib.Path, float] = {}
    for test in tests:
        assert test.path is not None
        seconds = timings.get(test.id, estimate)
        total_seconds += seconds
        # Even unmeasured cases should contribute to file balancing.
        costs[test.path] = costs.get(test.path, 0.0) + max(0.001, seconds)
    # Budget ten seconds of work for each additional process.
    count = min(cpus, len(costs), 4, 1 + int(total_seconds / 10))
    if count == 1:
        return WorkerPlan(1)
    return WorkerPlan(count, _balance_files(costs, count))


def _balance_files(costs: dict[pathlib.Path, float], count: int) -> dict[pathlib.Path, int]:
    """
    Assign costly files first so smaller ones can fill the remaining gaps.
    """
    loads = [0.0] * count
    assignments = {}
    for path in sorted(costs, key=costs.__getitem__, reverse=True):
        worker = loads.index(min(loads))
        loads[worker] += costs[path]
        assignments[path] = worker
    return assignments


def _timings(root: pathlib.Path) -> dict[str, float]:
    """
    Load scheduling hints when available.
    """
    try:
        hints = json.loads((root / ".engtest" / "timings.json").read_bytes())
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(hints, dict):
        return {}
    return {key: seconds for key, seconds in hints.items() if type(seconds) in (int, float) and 0 <= seconds <= 86_400}


def save_timings(root: pathlib.Path, results: list[TestResult]) -> None:
    """
    Keep the most recent 20,000 measurements, including skipped cases.
    """
    if not results:
        return
    path = root / ".engtest" / "timings.json"
    timings = _timings(root)
    for result in results:
        timings.pop(result.id, None)
        timings[result.id] = result.duration
    recent = dict(list(timings.items())[-20_000:])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as directory:
            temporary = pathlib.Path(directory) / path.name
            temporary.write_text(json.dumps(recent), encoding="utf-8")
            temporary.replace(path)
    except OSError:
        pass  # Scheduling hints are optional.


def _available_cpus() -> int:
    """
    Respect CPU availability for this process where supported.
    """
    if hasattr(os, "process_cpu_count"):
        return os.process_cpu_count() or 1
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0)) or 1
    return os.cpu_count() or 1
