from engtest.discovery import TestCase
from engtest.execution import run_tests

# ---- Helpers ----


def succeeds() -> None:
    assert 1 + 2 == 3


def fails_an_assertion() -> None:
    assert False, "deliberate failure"


# ---- Tests ----


def test_failure() -> None:
    """
    A failed assertion produces a timed result with the original exception
    type and message.
    """
    failing_test = TestCase("test_math.py::test_addition", fails_an_assertion)

    (result,) = run_tests([failing_test], seed=12345)

    assert result.id == "test_math.py::test_addition"
    assert result.failure is not None
    assert result.failure.exc_type is AssertionError
    assert "AssertionError: deliberate failure" in "".join(result.failure.format())
    assert result.duration >= 0


def test_passing_function_has_no_failure() -> None:
    """
    When a function completes normally, the runner records its case ID and
    an empty failure field.
    """
    passing_test = TestCase("test_math.py::test_addition", succeeds)

    (result,) = run_tests([passing_test], seed=12345)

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

    first_run = run_tests([addition, division, subtraction], seed=12345)
    replay = run_tests([subtraction, division, addition], seed=12345)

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

    first_run = run_tests(tests, seed=12345)
    second_run = run_tests(tests, seed=10)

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
