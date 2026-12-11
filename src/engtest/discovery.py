"""
Find test files and collect the functions they define.
"""

import collections
import collections.abc
import dataclasses
import fnmatch
import functools
import inspect
import os
import pathlib
import sys
import types

from engtest import _param_rows
from engtest._testdata import Case, TestDataError, _DataGlob, test_data_context
from engtest.failures import Failure, snapshot_exception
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
    path: pathlib.Path | None = None
    data_file: pathlib.Path | None = None


@dataclasses.dataclass(frozen=True)
class DiscoveryError:
    """
    A discovery problem tied to a target, path, or test ID.

    Import exceptions include a traceback for the report.
    """

    path: str
    message: str
    failure: Failure | None = None
    location: tuple[str, int] | None = None


@dataclasses.dataclass(frozen=True)
class Target:
    """
    The parsed path, function pattern and exact row label used during collection.
    """

    path: str | None = None
    function_pattern: str | None = None
    row_label: str | None = None

    @classmethod
    def parse(cls, text: str | None) -> "Target | DiscoveryError":
        """
        Parse a Target and validate its optional function pattern and row label.
        """
        if text is None:
            return cls()
        path, separator, function = text.partition("::")
        pattern, row_separator, suffix = function.partition("[")
        if (
            not path
            or (separator and not pattern.replace("*", "_").isidentifier())
            or (row_separator and (len(suffix) < 2 or not suffix.endswith("]")))
        ):
            return DiscoveryError(
                text, "Expected DIR, FILE, or FILE::FUNCTION_PATTERN[ROW]"
            )
        return cls(path, pattern or None, suffix[:-1] if row_separator else None)


@dataclasses.dataclass
class Discovery:
    """
    The tests and errors collected for one selection.

    Tests from other files remain available when discovery encounters errors.
    """

    tests: list[TestCase] = dataclasses.field(default_factory=list)
    errors: list[DiscoveryError] = dataclasses.field(default_factory=list)
    target: Target = Target()


def discover(root: pathlib.Path, target: str | None = None) -> Discovery:
    """
    Collect tests recursively from root or a selected directory. A file target
    can select by function pattern and exact parameter row label.

    Resolve relative targets against root. Return discovery errors alongside
    any tests that could be collected.
    """
    root = root.absolute()
    selection = Target.parse(target)
    if isinstance(selection, DiscoveryError):
        return Discovery(errors=[selection])
    discovery = Discovery(target=selection)
    if selection.path is None:
        return _discover_directory(root, root, discovery)

    try:
        path = root / selection.path
        is_directory = selection.function_pattern is None and path.is_dir()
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
        discovery.errors.append(DiscoveryError(selection.path, str(exc)))
        return discovery

    if is_directory:
        return _discover_directory(root, path, discovery)

    if not is_test_file:
        message = f"Expected an existing {TEST_FILE_PATTERN} file"
        if selection.function_pattern is None:
            message += " or directory"
        discovery.errors.append(DiscoveryError(selection.path, message))
        return discovery

    collect_file(root, path, discovery)
    return discovery


def _discover_directory(
    root: pathlib.Path, directory: pathlib.Path, discovery: Discovery
) -> Discovery:
    """
    Collect tests under directory, using root as the base for path labels.
    """
    for path in _test_files(root, directory, discovery.errors):
        collect_file(root, path, discovery)
    return discovery


def collect_file(
    root: pathlib.Path,
    path: pathlib.Path,
    discovery: Discovery,
) -> None:
    """
    Import one file and collect its synchronous, non-generator test functions.
    """
    label = _path_label(root, path)
    try:
        with test_data_context(path):
            module = load_test_module(path)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - Report errors from imported test code.
        discovery.errors.append(
            DiscoveryError(
                label,
                "Could not import test module",
                Failure.from_traceback(snapshot_exception(exc)),
            )
        )
        return

    function_pattern = discovery.target.function_pattern
    for name, function in vars(module).items():
        if not (
            isinstance(name, str)
            and name.startswith("test_")
            and (not function_pattern or fnmatch.fnmatchcase(name, function_pattern))
            and inspect.isfunction(function)
            and function.__module__ == module.__name__
        ):
            continue

        _collect_function(f"{label}::{name}", function, path, discovery)


def _collect_function(
    test_id: str,
    function: types.FunctionType,
    path: pathlib.Path,
    discovery: Discovery,
) -> None:
    """
    Reject unsupported Test Functions and collect their selected cases.
    """
    if (
        inspect.iscoroutinefunction(function)
        or inspect.isasyncgenfunction(function)
        or inspect.isgeneratorfunction(function)
    ):
        discovery.errors.append(
            DiscoveryError(
                test_id,
                "Expected a synchronous, non-generator function",
                location=(
                    function.__code__.co_filename,
                    function.__code__.co_firstlineno,
                ),
            )
        )
        return

    rows = _param_rows(function)
    if rows:
        _collect_parameter_rows(test_id, function, rows, path, discovery)
    elif discovery.target.row_label is None:
        discovery.tests.append(TestCase(test_id, function, path))


def _collect_parameter_rows(
    test_id: str,
    function: types.FunctionType,
    rows: tuple[tuple[object, ...], ...],
    path: pathlib.Path,
    discovery: Discovery,
) -> None:
    """
    Collect each row that binds to the function and report invalid rows.
    """
    location = (function.__code__.co_filename, function.__code__.co_firstlineno)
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
            DiscoveryError(
                test_id, f"Could not inspect test signature: {exc}", location=location
            )
        )
        return

    parameter_rows, expansion_errors = _expand_parameter_rows(rows, path)
    discovery.errors.extend(
        DiscoveryError(test_id, message, location=location)
        for message in expansion_errors
    )
    _bind_parameter_rows(test_id, function, signature, parameter_rows, path, discovery)


def _bind_parameter_rows(
    test_id: str,
    function: types.FunctionType,
    signature: inspect.Signature,
    parameter_rows: list["_ParameterRow"],
    path: pathlib.Path,
    discovery: Discovery,
) -> None:
    """
    Bind selected rows to the signature and report ambiguous labels once.
    """
    location = (function.__code__.co_filename, function.__code__.co_firstlineno)
    row_label = discovery.target.row_label
    duplicates = {
        label
        for label, count in collections.Counter(
            row.label for row in parameter_rows
        ).items()
        if count > 1
    }
    reported_duplicates: set[str] = set()
    for row in parameter_rows:
        if row_label is not None and row.label != row_label:
            continue
        row_id = f"{test_id}[{row.label}]"
        if row.label in duplicates:
            if row.label not in reported_duplicates:
                discovery.errors.append(
                    DiscoveryError(
                        row_id,
                        "Duplicate parameter row label; use distinct glob patterns or names",
                        location=location,
                    )
                )
                reported_duplicates.add(row.label)
            continue
        try:
            signature.bind(*row.args)
        except TypeError as exc:
            discovery.errors.append(
                DiscoveryError(
                    row_id, f"Invalid parameter row: {exc}", location=location
                )
            )
        else:
            discovery.tests.append(
                TestCase(
                    row_id, functools.partial(function, *row.args), path, row.data_file
                )
            )


@dataclasses.dataclass(frozen=True)
class _ParameterRow:
    label: str
    args: tuple[object, ...]
    data_file: pathlib.Path | None = None


def _expand_parameter_rows(
    rows: tuple[tuple[object, ...], ...], path: pathlib.Path
) -> tuple[list[_ParameterRow], list[str]]:
    """
    Expand declarations in decorator order, retaining errors from invalid globs.
    """
    parameter_rows: list[_ParameterRow] = []
    errors: list[str] = []
    for index, args in enumerate(rows):
        source = next((arg for arg in args if isinstance(arg, _DataGlob)), None)
        if source is None:
            parameter_rows.append(_ParameterRow(str(index), args))
            continue
        try:
            if len(args) != 1:
                raise TestDataError(
                    "a test data glob must be the sole argument to param"
                )
            entries = source.entries(path)
        except TestDataError as exc:
            errors.append(str(exc))
            continue
        for label, entry in entries:
            if source.kind == "file":
                parameter_rows.append(_ParameterRow(label, (entry,), entry))
            else:
                parameter_rows.append(_ParameterRow(label, (Case(entry),)))

    return parameter_rows, errors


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
    __pycache__, testdata directories, and directory symlinks.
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
            if not name.startswith(".") and name not in {"__pycache__", "testdata"}
        )
        yield from (
            path / filename
            for filename in sorted(filenames)
            if fnmatch.fnmatchcase(filename, TEST_FILE_PATTERN)
        )
