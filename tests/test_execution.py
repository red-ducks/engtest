import pathlib
from contextvars import Context, copy_context

from engtest import TestDataError, data
from engtest.discovery import Discovery, TestCase
from engtest.execution import run_tests
from engtest.parallel import run_parallel

# ---- Helpers ----


def succeeds() -> None:
    """
    Provide a passing callable for execution result tests.
    """
    assert 1 + 2 == 3


def fails_an_assertion() -> None:
    """
    Emit a deliberate assertion failure so execution can capture its message.
    """
    assert False, "deliberate failure"


# ---- Tests ----


def test_failure() -> None:
    """
    A failed assertion produces a timed result with the original exception
    type and message.
    """
    failing_test = TestCase("test_math.py::test_addition", fails_an_assertion)

    (result,) = run_tests([failing_test], seed=12345).tests

    assert result.id == "test_math.py::test_addition"
    assert result.failure is not None
    assert result.failure.name == "AssertionError"
    assert "AssertionError: deliberate failure" in result.failure.traceback
    assert result.duration >= 0


def test_passing_function_has_no_failure() -> None:
    """
    When a function completes normally, the runner records its case ID and
    an empty failure field.
    """
    passing_test = TestCase("test_math.py::test_addition", succeeds)

    execution = run_tests([passing_test], seed=12345)

    (result,) = execution.tests
    assert execution.discovery_errors == []
    assert result.id == "test_math.py::test_addition"
    assert result.failure is None


def test_temporary_data_context_ends_with_the_case() -> None:
    """
    A saved context cannot reuse a case's temporary directory scope after it ends.
    """
    paths: list[pathlib.Path] = []
    contexts: list[Context] = []

    def create_directory() -> None:
        """
        Create Test Data in the active thread and retain its execution context.
        """
        paths.append(data.tempdir())
        contexts.append(copy_context())

    case = TestCase("test_project.py::test_project", create_directory)
    (result,) = run_tests([case], seed=None).tests
    assert result.failure is None
    (root,) = paths
    assert not root.exists()
    (context,) = contexts
    try:
        context.run(data.tempdir)
    except TestDataError as exc:
        assert "requires an executing Engtest Test Case" in str(exc)
    else:
        raise AssertionError("the completed case still owns temporary directories")


def test_same_seed_replays_order_with_reversed_input() -> None:
    """
    Replay depends on the seed and case IDs even if discovery supplies cases
    in a different order.
    """
    addition = TestCase("test_math.py::test_addition", succeeds)
    division = TestCase("test_math.py::test_division", succeeds)
    subtraction = TestCase("test_math.py::test_subtraction", succeeds)

    first_run = run_tests([addition, division, subtraction], seed=12345).tests
    replay = run_tests([subtraction, division, addition], seed=12345).tests

    first_order = [result.id for result in first_run]
    assert sorted(first_order) == [
        "test_math.py::test_addition",
        "test_math.py::test_division",
        "test_math.py::test_subtraction",
    ]
    assert [result.id for result in replay] == first_order


def test_changing_the_seed_can_change_execution_order() -> None:
    """
    Running the same cases with two different seeds can yield different
    execution orders.
    """
    tests = [
        TestCase("test_math.py::test_addition", succeeds),
        TestCase("test_math.py::test_division", succeeds),
        TestCase("test_math.py::test_subtraction", succeeds),
    ]

    first_run = run_tests(tests, seed=12345).tests
    second_run = run_tests(tests, seed=10).tests

    assert [result.id for result in first_run] != [result.id for result in second_run]


def test_running_tests_preserves_the_input_order() -> None:
    """
    Shuffling the execution order leaves the caller's list in its original
    order.
    """
    subtraction = TestCase("test_math.py::test_subtraction", succeeds)
    addition = TestCase("test_math.py::test_addition", succeeds)
    division = TestCase("test_math.py::test_division", succeeds)
    tests = [subtraction, division, addition]

    run_tests(tests, seed=12345)

    assert tests == [subtraction, division, addition]


def test_parallel_execution_returns_worker_discovery_errors() -> None:
    """
    An unavailable test file produces a worker error and preserves the initial discovery.
    """
    root = data.tempdir()
    case = TestCase("test_gone.py::test_case", succeeds, root / "test_gone.py")
    discovery = Discovery(tests=[case])

    execution = run_parallel(root, None, discovery, seed=None, workers=2)

    assert discovery.errors == []
    assert execution.tests == []
    assert [error.path for error in execution.discovery_errors] == ["test_gone.py"]
