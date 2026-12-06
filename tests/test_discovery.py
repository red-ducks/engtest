import pathlib

from engtest.discovery import discover

# The hidden directory keeps these sample projects out of the self-test suite.
FIXTURES = pathlib.Path(__file__).resolve().parent / ".fixtures"


def test_discovers_package_tests_that_use_absolute_imports() -> None:
    """
    A package test can import a sibling by its qualified name. Discovery
    reports the test ID relative to the project root.
    """
    project = FIXTURES / "absolute_imports"

    discovery = discover(project)

    assert not discovery.errors, discovery.errors
    assert [test.id for test in discovery.tests] == [
        "engtest_example/test_math.py::test_addition",
    ]


def test_discovers_local_functions_and_ignores_imported_functions() -> None:
    """
    A test module may import a Python function and bind it to a test_* name
    without adding another case to the suite.
    """
    project = FIXTURES / "imported_functions"

    discovery = discover(project)

    assert not discovery.errors, discovery.errors
    assert [test.id for test in discovery.tests] == ["test_math.py::test_addition"]


def test_async_function_is_a_discovery_error() -> None:
    """
    An async test is reported as a discovery error before its coroutine can
    be mistaken for a completed test.
    """
    project = FIXTURES / "async_function"

    discovery = discover(project)

    assert not discovery.tests
    assert [error.path for error in discovery.errors] == [
        "test_async.py::test_download",
    ]


def test_generator_function_is_a_discovery_error() -> None:
    """
    A generator test is reported as a discovery error because calling it
    would leave its body unexecuted.
    """
    project = FIXTURES / "generator_function"

    discovery = discover(project)

    assert not discovery.tests
    assert [error.path for error in discovery.errors] == [
        "test_generator.py::test_count",
    ]
