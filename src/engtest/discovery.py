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
    Collect tests recursively from root or a selected directory. For a file
    target, optionally match function names using a pattern with `*` wildcards.
    An exact function name can include a Parameter Row index.

    Resolve relative targets against root. Return discovery errors alongside
    any tests that could be collected.
    """
    if target is None:
        return _discover_directory(root, root)

    path_text, separator, selection = target.rpartition("::")
    if not separator:
        path_text = selection
        selection = ""
    function_pattern, row_separator, row = selection.partition("[")
    selected_row = row.removesuffix("]")
    if (
        not path_text
        or (separator and not function_pattern.replace("*", "_").isidentifier())
        or (
            row_separator
            and not (
                function_pattern.isidentifier()
                and row.endswith("]")
                and selected_row.isascii()
                and selected_row.isdecimal()
            )
        )
    ):
        return Discovery(
            errors=[
                DiscoveryError(
                    target,
                    "Expected DIR, FILE, FILE::FUNCTION_PATTERN, or FILE::FUNCTION[INDEX]",
                )
            ]
        )

    try:
        root = root.absolute()
        path = root / path_text
        is_directory = not separator and path.is_dir()
        if is_directory and ".." in path.parts:
            # A symlink before ".." can lead to a different parent.
            path = path.resolve(strict=True)
        else:
            path = pathlib.Path(os.path.abspath(path))
        is_test_file = (
            not is_directory
            and fnmatch.fnmatchcase(path.name, TEST_FILE_PATTERN)
            and path.is_file()
        )
    except (OSError, RuntimeError, ValueError) as exc:
        return Discovery(errors=[DiscoveryError(path_text, str(exc))])

    if is_directory:
        return _discover_directory(root, path)

    if not is_test_file:
        message = f"Expected an existing {TEST_FILE_PATTERN} file"
        if not separator:
            message += " or directory"
        return Discovery(errors=[DiscoveryError(path_text, message)])

    discovery = Discovery()
    _collect_file(
        root,
        path,
        discovery,
        function_pattern or None,
        selected_row if row_separator else None,
    )
    return discovery


def _discover_directory(root: pathlib.Path, directory: pathlib.Path) -> Discovery:
    """
    Collect tests under directory, using root as the base for path labels.
    """
    discovery = Discovery()
    for path in _test_files(root, directory, discovery.errors):
        _collect_file(root, path, discovery)
    return discovery


def _collect_file(
    root: pathlib.Path,
    path: pathlib.Path,
    discovery: Discovery,
    function_pattern: str | None = None,
    selected_row: str | None = None,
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
            _collect_parameter_rows(test_id, function, rows, discovery, selected_row)
        elif selected_row is None:
            discovery.tests.append(TestCase(test_id, function))


def _collect_parameter_rows(
    test_id: str,
    function: collections.abc.Callable[..., object],
    rows: tuple[tuple[object, ...], ...],
    discovery: Discovery,
    selected_row: str | None,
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
        if selected_row is not None and str(index) != selected_row:
            continue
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
    root: pathlib.Path, directory: pathlib.Path, errors: list[DiscoveryError]
) -> collections.abc.Iterator[pathlib.Path]:
    """
    Yield matching test files under directory and label walk errors from root.

    Below the starting directory, skip hidden directories, virtual environments,
    __pycache__, and directory symlinks.
    """

    def record_error(exc: OSError) -> None:
        """
        Record the failed path, falling back to the starting directory.
        """
        path = pathlib.Path(exc.filename) if exc.filename else directory
        errors.append(DiscoveryError(_path_label(root, path), str(exc)))

    for dirpath, subdirs, filenames in os.walk(directory, onerror=record_error):
        path = pathlib.Path(dirpath)
        if path != directory and "pyvenv.cfg" in filenames:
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
