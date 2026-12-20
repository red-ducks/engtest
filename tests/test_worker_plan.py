"""
Exercise scheduling with selected cases and prior measurements.
"""

import pathlib

from engtest import data, param
from engtest.discovery import TestCase
from engtest.execution import TestResult
from engtest.worker_plan import plan_workers, save_timings

# --- Helpers ---


def _cases(count: int, files: int = 4) -> list[TestCase]:
    """
    Distribute selected cases over a fixed number of files.
    """
    cases = []
    for index in range(count):
        path = pathlib.Path(f"test_{index % files}.py")
        cases.append(TestCase(f"{path}::test_{index}", lambda: None, path))
    return cases


# --- Tests ---


@param(0, 0)
@param(1, 1)
@param(250, 1)
@param(12_000, 1)
def test_cold_default(count: int, expected: int) -> None:
    """
    Start a default selection without spawning workers on a cold cache.
    """
    root = data.tempdir()

    plan = plan_workers(root, None, _cases(count), full=False, cpus=16)

    assert plan.count == expected


@param(0, 0)
@param(1, 1)
@param(6, 6)
@param(10, 7)
def test_numeric_override(workers: int, expected: int) -> None:
    """
    Numeric requests can spread one file across more workers than CPUs.
    """
    root = data.tempdir()

    plan = plan_workers(root, workers, _cases(7, files=1), full=False, cpus=2)

    assert plan.count == expected


@param(63, 8, 16, 1)
@param(64, 8, 16, 4)
@param(100, 8, 2, 2)
@param(100, 3, 16, 3)
def test_cold_all(count: int, files: int, cpus: int, expected: int) -> None:
    """
    A large first full run respects CPU, file and automatic process limits.
    """
    root = data.tempdir()

    plan = plan_workers(root, "auto", _cases(count, files), full=True, cpus=cpus)

    assert plan.count == expected


@param(False, 2)
@param(True, 1)
def test_measured_selection(full: bool, expected: int) -> None:
    """
    Refresh measured cases and retain skipped timings across partial and empty runs.
    """
    root = data.tempdir()
    cases = _cases(100)
    save_timings(root, [TestResult(case.id, 0.001, None) for case in cases])
    save_timings(root, [TestResult(case.id, 6, None) for case in cases[:2]])
    save_timings(root, [])
    selected = cases[2:] if full else cases[:2]
    requested = "auto" if full else None

    plan = plan_workers(root, requested, selected, full=full, cpus=8)

    assert plan.count == expected


@param('{"test_0.py::test_0": ' + "9" * 400 + "}")
@param("bad json")
@param("[]")
@param('{"test_0.py::test_0": -100, "test_1.py::test_1": true}')
@param('{"test_0.py::test_0": 1e400, "test_1.py::test_1": "slow"}')
def test_invalid_history(content: str) -> None:
    """
    Unusable timing hints never block a run.
    """
    root = data.tempdir()
    (root / ".engtest").mkdir()
    (root / ".engtest" / "timings.json").write_text(content)

    plan = plan_workers(root, None, _cases(64), full=True, cpus=8)

    assert plan.count == 4


def test_unavailable_timing_storage() -> None:
    """
    A failed timing update leaves the cold-start behavior available.
    """
    root = data.tempdir()
    (root / ".engtest" / "timings.json").mkdir(parents=True)

    save_timings(root, [TestResult("test_0.py::test_0", 25, None)])

    assert plan_workers(root, None, _cases(4), full=False, cpus=8).count == 1


def test_partial_history_balances_whole_files() -> None:
    """
    Put two costly files on separate workers and give each some unmeasured work.
    """
    root = data.tempdir()
    cases = _cases(8)
    save_timings(root, [TestResult(case.id, 8, None) for case in cases[:2]])

    plan = plan_workers(root, None, cases, full=False, cpus=4)

    assert plan.count == 2
    assert plan.by_file[pathlib.Path("test_0.py")] != plan.by_file[pathlib.Path("test_1.py")]
    assert sorted(plan.by_file.values()) == [0, 0, 1, 1]
