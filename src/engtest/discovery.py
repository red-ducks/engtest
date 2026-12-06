"""
Find test files and collect the functions they define.
"""

import collections.abc
import dataclasses
import fnmatch
import functools
import inspect
import os
import pathlib
import sys
import traceback as traceback_module

from engtest import _param_rows
from engtest.module_loading import load_test_module

TEST_FILE_PATTERN = "test_*.py"


@dataclasses.dataclass(frozen=True)
class TestCase:
    """
    A collected call and its stable test ID.

    The runner calls the function without arguments.
    """

    id: str
    function: collections.abc.Callable[[], object]


@dataclasses.dataclass(frozen=True)
class DiscoveryError:
    """
    A discovery problem tied to a target, path, or test ID.

    Import exceptions include a traceback for the report.
    """

    path: str
    message: str
    traceback: traceback_module.TracebackException | None = None


@dataclasses.dataclass
class Discovery:
    """
    The tests and errors collected for one selection.

    Tests from other files remain available when discovery encounters errors.
    """

    tests: list[TestCase] = dataclasses.field(default_factory=list)
    errors: list[DiscoveryError] = dataclasses.field(default_factory=list)


def discover(root: pathlib.Path, target: str | None = None) -> Discovery:
    """
    Collect tests recursively from root, or select a file and optionally
    match its function names using a pattern containing `*` wildcards.

    Resolve relative targets against root. Return discovery errors alongside
    any tests that could be collected.
    """
    if target is None:
        discovery = Discovery()
        for path in _test_files(root, discovery.errors):
            _collect_file(root, path, discovery)
        return discovery

    filename, separator, function_pattern = target.partition("::")
    if not filename or (
        separator and not function_pattern.replace("*", "_").isidentifier()
    ):
        return Discovery(
            errors=[DiscoveryError(target, "Expected FILE or FILE::FUNCTION_PATTERN")]
        )

    try:
        path = pathlib.Path(os.path.abspath(root / filename))
        is_test_file = (
            fnmatch.fnmatchcase(path.name, TEST_FILE_PATTERN) and path.is_file()
        )
    except (OSError, ValueError) as exc:
        return Discovery(errors=[DiscoveryError(filename, str(exc))])

    if not is_test_file:
        message = f"Expected an existing {TEST_FILE_PATTERN} file"
        return Discovery(errors=[DiscoveryError(filename, message)])

    discovery = Discovery()
    _collect_file(root, path, discovery, function_pattern or None)
    return discovery


def _collect_file(
    root: pathlib.Path,
    path: pathlib.Path,
    discovery: Discovery,
    function_pattern: str | None = None,
) -> None:
    """
    Import one file and collect its synchronous, non-generator test functions.
    """
    label = _path_label(root, path)
    try:
        module = load_test_module(path)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - Report errors from imported test code.
        discovery.errors.append(
            DiscoveryError(
                label,
                "Could not import test module",
                traceback_module.TracebackException.from_exception(exc),
            )
        )
        return

    for name, function in vars(module).items():
        if not (
            isinstance(name, str)
            and name.startswith("test_")
            and (
                function_pattern is None or fnmatch.fnmatchcase(name, function_pattern)
            )
            and inspect.isfunction(function)
            and function.__module__ == module.__name__
        ):
            continue

        test_id = f"{label}::{name}"
        if (
            inspect.iscoroutinefunction(function)
            or inspect.isasyncgenfunction(function)
            or inspect.isgeneratorfunction(function)
        ):
            discovery.errors.append(
                DiscoveryError(
                    test_id, "Expected a synchronous, non-generator function"
                )
            )
            continue

        rows = _param_rows(function)
        if rows:
            _collect_parameter_rows(test_id, function, rows, discovery)
        else:
            discovery.tests.append(TestCase(test_id, function))


def _collect_parameter_rows(
    test_id: str,
    function: collections.abc.Callable[..., object],
    rows: tuple[tuple[object, ...], ...],
    discovery: Discovery,
) -> None:
    """
    Collect each row that binds to the function and report invalid rows.
    """
    try:
        if sys.version_info >= (3, 14):
            # Binding arguments does not require evaluating deferred annotations.
            import annotationlib

            signature = inspect.signature(
                function,
                follow_wrapped=False,
                annotation_format=annotationlib.Format.STRING,
            )
        else:
            signature = inspect.signature(function, follow_wrapped=False)
    except (TypeError, ValueError) as exc:
        discovery.errors.append(
            DiscoveryError(test_id, f"Could not inspect test signature: {exc}")
        )
        return

    for index, args in enumerate(rows):
        row_id = f"{test_id}[{index}]"
        try:
            signature.bind(*args)
        except TypeError as exc:
            discovery.errors.append(
                DiscoveryError(row_id, f"Invalid parameter row: {exc}")
            )
        else:
            discovery.tests.append(TestCase(row_id, functools.partial(function, *args)))


def _path_label(root: pathlib.Path, path: pathlib.Path) -> str:
    """
    Display paths inside root relative to it and use other paths as given.
    """
    if path.is_relative_to(root):
        return path.relative_to(root).as_posix()
    return path.as_posix()


def _test_files(
    root: pathlib.Path, errors: list[DiscoveryError]
) -> collections.abc.Iterator[pathlib.Path]:
    """
    Yield matching test files in traversal order.

    Skip hidden directories, virtual environments, __pycache__, and directory
    symlinks. Record filesystem walk errors for the caller.
    """

    def record_error(exc: OSError) -> None:
        """
        Record the failed path, falling back to the root if unavailable.
        """
        path = pathlib.Path(exc.filename) if exc.filename else root
        errors.append(DiscoveryError(_path_label(root, path), str(exc)))

    for directory, subdirs, filenames in os.walk(root, onerror=record_error):
        path = pathlib.Path(directory)
        if path != root and "pyvenv.cfg" in filenames:
            subdirs.clear()
            continue
        subdirs[:] = sorted(
            name
            for name in subdirs
            if not name.startswith(".") and name != "__pycache__"
        )
        yield from (
            path / filename
            for filename in sorted(filenames)
            if fnmatch.fnmatchcase(filename, TEST_FILE_PATTERN)
        )
