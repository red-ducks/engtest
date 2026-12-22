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
import types

from engtest import _param_rows
from engtest._testdata import Case, TestDataError, _DataGlob, test_data_context
from engtest.failures import Failure, snapshot_exception
from engtest.module_loading import load_test_module

if sys.version_info >= (3, 14):
    import annotationlib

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
        invalid_target = not path or (separator and not pattern.replace("*", "_").isidentifier())
        if invalid_target or (row_separator and _invalid_row_suffix(suffix)):
            return DiscoveryError(text, "Expected DIR, FILE, or FILE::FUNCTION_PATTERN[ROW]")
        return cls(path, pattern or None, suffix[:-1] if row_separator else None)


def _invalid_row_suffix(suffix: str) -> bool:
    """
    Require a nonempty row label followed by a closing bracket.
    """
    return len(suffix) < 2 or not suffix.endswith("]")


@dataclasses.dataclass
class Discovery:
    """
    The tests and errors collected for one selection.

    Tests from other files remain available when discovery encounters errors.
    """

    tests: list[TestCase] = dataclasses.field(default_factory=list)
    errors: list[DiscoveryError] = dataclasses.field(default_factory=list)
    target: Target = Target()
    suite_scoped: bool = False
    reused_ids: set[str] = dataclasses.field(default_factory=set)


def target_path(root: pathlib.Path, target: Target) -> tuple[pathlib.Path, bool]:
    """
    Keep lexical Test ID paths except when a directory symlink precedes a parent traversal.
    """
    path = root / (target.path or ".")
    directory = target.function_pattern is None and path.is_dir()
    if directory and ".." in path.parts:
        return path.resolve(strict=True), True
    return pathlib.Path(os.path.abspath(path)), directory


def skipped_directory_name(name: str) -> bool:
    """
    Identify directory names excluded below a recursive Target.
    """
    return name.startswith(".") or name in {"__pycache__", "testdata"}


def discover(
    root: pathlib.Path,
    target: str | None = None,
    *,
    directories: tuple[pathlib.Path, ...] = (),
    suite_scoped: bool = False,
) -> Discovery:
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
    discovery = Discovery(target=selection, suite_scoped=suite_scoped)
    if selection.path is None:
        return _discover_directories(root, directories or (root,), discovery)

    try:
        path, is_directory = target_path(root, selection)
        is_test_file = not is_directory and fnmatch.fnmatchcase(path.name, TEST_FILE_PATTERN) and path.is_file()
    except (OSError, RuntimeError, ValueError) as exc:
        discovery.errors.append(DiscoveryError(selection.path, str(exc)))
        return discovery

    if is_directory:
        return _discover_directories(root, (path,), discovery)

    if not is_test_file:
        message = f"Expected an existing {TEST_FILE_PATTERN} file"
        if selection.function_pattern is None:
            message += " or directory"
        discovery.errors.append(DiscoveryError(selection.path, message))
        return discovery

    collect_file(root, path, discovery)
    return discovery


def _discover_directories(
    root: pathlib.Path,
    directories: tuple[pathlib.Path, ...],
    discovery: Discovery,
) -> Discovery:
    """
    Collect each directory once, using root as the base for path labels.
    """
    for path in iter_test_files(root, directories, discovery):
        collect_file(root, path, discovery)
    return discovery


def iter_test_files(
    root: pathlib.Path, directories: tuple[pathlib.Path, ...], discovery: Discovery
) -> collections.abc.Iterator[pathlib.Path]:
    """
    Walk the requested scope without importing Test Files.
    """
    visited: set[pathlib.Path] = set()
    for directory in sorted(directories):
        if directory in visited:
            continue
        scoped_root = discovery.suite_scoped or (discovery.target.path is None and directory != root)
        yield from _test_files(root, directory, discovery.errors, visited, suite_scoped=scoped_root)


def collect_file(
    root: pathlib.Path,
    path: pathlib.Path,
    discovery: Discovery,
) -> None:
    """
    Import one file and collect its synchronous, non-generator test functions.
    """
    label = _path_label(root, path)
    if not _eligible_file(root, path, discovery.suite_scoped):
        discovery.errors.append(DiscoveryError(label, "Test File is no longer a regular path within the project"))
        return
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
        matches_name = (
            isinstance(name, str)
            and name.startswith("test_")
            and (not function_pattern or fnmatch.fnmatchcase(name, function_pattern))
        )
        local_test = matches_name and inspect.isfunction(function) and function.__module__ == module.__name__
        if not local_test:
            continue

        _collect_function(f"{label}::{name}", function, path, discovery)


def _collect_function(
    test_id: str,
    function: types.FunctionType,
    path: pathlib.Path,
    discovery: Discovery,
) -> None:
    """
    Collect selected Test Cases or report unsupported function types.
    """
    unsupported = (
        inspect.iscoroutinefunction(function)
        or inspect.isasyncgenfunction(function)
        or inspect.isgeneratorfunction(function)
    )
    if unsupported:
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
        signature = _test_signature(function)
    except (TypeError, ValueError) as exc:
        discovery.errors.append(DiscoveryError(test_id, f"Could not inspect test signature: {exc}", location=location))
        return

    parameter_rows, expansion_errors = _expand_parameter_rows(rows, path)
    discovery.errors.extend(DiscoveryError(test_id, message, location=location) for message in expansion_errors)
    rows_by_label = _selected_rows(parameter_rows, discovery.target.row_label)
    for label, row in rows_by_label.items():
        row_id = f"{test_id}[{label}]"
        if row is None:
            discovery.errors.append(
                DiscoveryError(
                    row_id,
                    "Duplicate parameter row label; use distinct glob patterns or names",
                    location=location,
                )
            )
            continue
        try:
            signature.bind(*row.args)
        except TypeError as exc:
            discovery.errors.append(DiscoveryError(row_id, f"Invalid parameter row: {exc}", location=location))
        else:
            discovery.tests.append(TestCase(row_id, functools.partial(function, *row.args), path, row.data_file))


def _test_signature(function: types.FunctionType) -> inspect.Signature:
    """
    Inspect parameters without evaluating deferred annotations.
    """
    if sys.version_info >= (3, 14):
        return inspect.signature(function, follow_wrapped=False, annotation_format=annotationlib.Format.STRING)
    return inspect.signature(function, follow_wrapped=False)


@dataclasses.dataclass(frozen=True)
class _ParameterRow:
    label: str
    args: tuple[object, ...]
    data_file: pathlib.Path | None = None


def _selected_rows(parameter_rows: list[_ParameterRow], row_label: str | None) -> dict[str, _ParameterRow | None]:
    """
    Keep selected rows in declaration order and mark duplicate labels with None.
    """
    rows_by_label: dict[str, _ParameterRow | None] = {}
    for row in parameter_rows:
        label = row.label
        if row_label is None or label == row_label:
            rows_by_label[label] = None if label in rows_by_label else row
    return rows_by_label


def _expand_parameter_rows(
    rows: tuple[tuple[object, ...], ...], path: pathlib.Path
) -> tuple[list[_ParameterRow], list[str]]:
    """
    Expand declarations in decorator order, retaining errors from invalid globs.
    """
    parameter_rows: list[_ParameterRow] = []
    errors: list[str] = []
    for index, args in enumerate(rows):
        try:
            parameter_rows.extend(_expand_row(index, args, path))
        except TestDataError as exc:
            errors.append(str(exc))
    return parameter_rows, errors


def _expand_row(index: int, args: tuple[object, ...], path: pathlib.Path) -> list[_ParameterRow]:
    """
    Resolve one declaration to an indexed row or a row per glob match.
    """
    source = next((arg for arg in args if isinstance(arg, _DataGlob)), None)
    if source is None:
        return [_ParameterRow(str(index), args)]
    if len(args) != 1:
        raise TestDataError("a test data glob must be the sole argument to param")
    entries = source.entries(path)
    if source.kind == "file":
        return [_ParameterRow(label, (entry,), entry) for label, entry in entries]
    return [_ParameterRow(label, (Case(entry),)) for label, entry in entries]


def _path_label(root: pathlib.Path, path: pathlib.Path) -> str:
    """
    Display paths inside root relative to it and use other paths as given.
    """
    if path.is_relative_to(root):
        return path.relative_to(root).as_posix()
    return path.as_posix()


def _test_files(
    root: pathlib.Path,
    directory: pathlib.Path,
    errors: list[DiscoveryError],
    visited: set[pathlib.Path],
    *,
    suite_scoped: bool,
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

    if suite_scoped and not _unlinked_path(root, directory):
        errors.append(DiscoveryError(_path_label(root, directory), "Suite directory is missing or linked"))
        return

    for dirpath, subdirs, filenames in os.walk(directory, onerror=record_error):
        path = pathlib.Path(dirpath)
        skip = _skip_subtree(root, directory, path, filenames, suite_scoped)
        if path in visited or skip:
            subdirs.clear()
            continue
        visited.add(path)
        subdirs[:] = sorted(name for name in subdirs if _eligible_directory(root, path / name, suite_scoped))
        yield from _matching_files(root, path, filenames, suite_scoped)


def _skip_subtree(
    root: pathlib.Path, directory: pathlib.Path, path: pathlib.Path, filenames: list[str], suite_scoped: bool
) -> bool:
    """
    Skip nested environments and suite paths that became linked during the walk.
    """
    nested_venv = path != directory and "pyvenv.cfg" in filenames
    changed_scope = suite_scoped and not _unlinked_path(root, path)
    return nested_venv or changed_scope


def _matching_files(
    root: pathlib.Path, path: pathlib.Path, filenames: list[str], suite_scoped: bool
) -> collections.abc.Iterator[pathlib.Path]:
    """
    Yield eligible Test Files in name order within one directory.
    """
    candidates = (path / name for name in sorted(filenames) if fnmatch.fnmatchcase(name, TEST_FILE_PATTERN))
    yield from (file for file in candidates if _eligible_file(root, file, suite_scoped))


def _eligible_directory(root: pathlib.Path, path: pathlib.Path, suite_scoped: bool) -> bool:
    """
    Prune ignored directories and, for Named Suites, links and junctions.
    """
    return not skipped_directory_name(path.name) and (not suite_scoped or _unlinked_path(root, path))


def _unlinked_path(root: pathlib.Path, path: pathlib.Path) -> bool:
    """
    Recognize a path inside the project without traversing links or junctions.
    """
    try:
        return path.is_relative_to(root) and path.resolve(strict=True) == path
    except (OSError, RuntimeError, ValueError):
        return False


def _eligible_file(root: pathlib.Path, path: pathlib.Path, suite_scoped: bool) -> bool:
    """
    Require a regular, unlinked file for Named Suite discovery.
    """
    return not suite_scoped or (_unlinked_path(root, path) and path.is_file())
