import pathlib
import shutil
from contextvars import Context, copy_context

from engtest import TestDataError, data, expect_error
from engtest.capture import capture_output
from engtest.discovery import Discovery, TestCase
from engtest.execution import ExecutionOptions, run_tests
from engtest.parallel import run_parallel
from engtest.worker_plan import WorkerPlan

# --- Helpers ---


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


# --- Tests ---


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


def test_worker_file_assignment_preserves_seed_order() -> None:
    """
    Each file stays on one worker while the results follow the Seed.
    """
    root = data.tempdir()
    source = pathlib.Path(__file__).parent / "data" / "worker-plan" / "siblings.py.txt"
    paths = [root / "test_a.py", root / "test_b.py"]
    shutil.copyfile(source, paths[0])
    shutil.copyfile(source, paths[1])
    cases = [TestCase(f"{p.name}::{name}", succeeds, p) for p in paths for name in ("test_one", "test_two")]
    plan = WorkerPlan(2, {paths[0]: 0, paths[1]: 1})
    serial = run_tests(cases, seed=42)

    with capture_output() as output:
        parallel = run_parallel(ExecutionOptions(root, seed=42, progress=print), None, Discovery(tests=cases), plan)

    assert output.stdout == "1 4\n2 4\n3 4\n4 4\n"
    assert [test.id for test in parallel.tests] == [test.id for test in serial.tests]
    pids = {test.id: test.output.stdout.strip() for test in parallel.tests}
    assert pids["test_a.py::test_one"] == pids["test_a.py::test_two"]
    assert pids["test_b.py::test_one"] == pids["test_b.py::test_two"]
    assert pids["test_a.py::test_one"] != pids["test_b.py::test_one"]


def test_serial_progress() -> None:
    """
    Report passing and failing cases outside the captured test output.
    """
    cases = [TestCase("a", succeeds), TestCase("b", fails_an_assertion)]

    with capture_output() as output:
        execution = run_tests(cases, seed=None, progress=print)

    assert output.stdout == "1 2\n2 2\n"
    assert [test.output.stdout for test in execution.tests] == ["", ""]


# --- Failures ---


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
    error = expect_error(TestDataError, context.run, data.tempdir)
    assert "requires an executing Engtest Test Case" in str(error)


def test_parallel_execution_returns_worker_discovery_errors() -> None:
    """
    An unavailable test file produces a worker error and preserves the initial discovery.
    """
    root = data.tempdir()
    case = TestCase("test_gone.py::test_case", succeeds, root / "test_gone.py")
    discovery = Discovery(tests=[case])

    execution = run_parallel(ExecutionOptions(root, seed=None), None, discovery, WorkerPlan(2))

    assert discovery.errors == []
    assert execution.tests == []
    assert [error.path for error in execution.discovery_errors] == ["test_gone.py"]
