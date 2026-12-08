"""
Find test files and collect the functions they define.
"""

import collections
import collections.abc
import dataclasses
import fnmatch
import inspect
import os
import pathlib
import sys
import types

from engtest import Test, _param_rows
from engtest._testdata import Case, TestDataError, _DataGlob, test_data_context
from engtest.failures import Failure, snapshot_exception
from engtest.module_loading import load_test_module

TEST_FILE_PATTERN = "test_*.py"


@dataclasses.dataclass(frozen=True)
class TestCase:
    """
    A collected call and its stable test ID.

    The runner supplies the row arguments and a context when requested.
    """

    id: str
    function: collections.abc.Callable[..., object]
    path: pathlib.Path | None = None
    data_file: pathlib.Path | None = None
    args: tuple[object, ...] = ()
    context_parameter: inspect.Parameter | None = None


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
    Collect tests recursively from root or a selected directory. A file target
    can select by function pattern and exact parameter row label.

    Resolve relative targets against root. Return discovery errors alongside
    any tests that could be collected.
    """
    root = root.absolute()
    if target is None:
        return _discover_directory(root, root)

    path_text, separator, function_target = target.partition("::")
    function_pattern, row_separator, row_suffix = function_target.partition("[")
    if (
        not path_text
        or (separator and not function_pattern.replace("*", "_").isidentifier())
        or (row_separator and (len(row_suffix) < 2 or not row_suffix.endswith("]")))
    ):
        return Discovery(
            errors=[
                DiscoveryError(
                    target, "Expected DIR, FILE, or FILE::FUNCTION_PATTERN[ROW]"
                )
            ]
        )

    try:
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
    collect_file(root, path, discovery, function_target)
    return discovery


def _discover_directory(root: pathlib.Path, directory: pathlib.Path) -> Discovery:
    """
    Collect tests under directory, using root as the base for path labels.
    """
    discovery = Discovery()
    for path in _test_files(root, directory, discovery.errors):
        collect_file(root, path, discovery)
    return discovery


def collect_file(
    root: pathlib.Path,
    path: pathlib.Path,
    discovery: Discovery,
    function_target: str = "",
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

    function_pattern, row_separator, row_suffix = function_target.partition("[")
    row_label = row_suffix[:-1] if row_separator else None
    for name, function in vars(module).items():
        if not (
            isinstance(name, str)
            and name.startswith("test_")
            and (not function_pattern or fnmatch.fnmatchcase(name, function_pattern))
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
                    test_id,
                    "Expected a synchronous, non-generator function",
                    location=(
                        function.__code__.co_filename,
                        function.__code__.co_firstlineno,
                    ),
                )
            )
            continue

        rows = _param_rows(function)
        if not rows and row_label is not None:
            continue

        location = (function.__code__.co_filename, function.__code__.co_firstlineno)
        try:
            signature = _test_signature(function)
            context_parameter = _context_parameter(signature, function.__globals__)
        except (TypeError, ValueError) as exc:
            discovery.errors.append(
                DiscoveryError(test_id, str(exc), location=location)
            )
            continue

        case = TestCase(test_id, function, path, context_parameter=context_parameter)
        if not rows:
            discovery.tests.append(case)
            continue
        if context_parameter is not None:
            parameters = [
                parameter
                for parameter in signature.parameters.values()
                if parameter is not context_parameter
            ]
            signature = signature.replace(parameters=parameters)
        _collect_parameter_rows(case, signature, rows, discovery, row_label, location)


def _test_signature(function: types.FunctionType) -> inspect.Signature:
    try:
        if sys.version_info >= (3, 14):
            import annotationlib

            return inspect.signature(
                function,
                follow_wrapped=False,
                annotation_format=annotationlib.Format.STRING,
            )
        return inspect.signature(function, follow_wrapped=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Could not inspect test signature: {exc}") from exc


def _context_parameter(
    signature: inspect.Signature, namespace: dict[str, object]
) -> inspect.Parameter | None:
    context_parameters = [
        parameter
        for parameter in signature.parameters.values()
        if _is_test_annotation(parameter.annotation, namespace)
    ]
    if not context_parameters:
        return None
    if len(context_parameters) > 1:
        raise ValueError("Expected at most one parameter annotated as Test")

    (parameter,) = context_parameters
    first = next(iter(signature.parameters.values()))
    if parameter.default is not inspect.Parameter.empty or not (
        parameter.kind == inspect.Parameter.KEYWORD_ONLY
        or (
            parameter is first
            and parameter.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        )
    ):
        raise ValueError(
            "A Test parameter must be required and first positional or keyword-only"
        )
    return parameter


def _is_test_annotation(annotation: object, namespace: dict[str, object]) -> bool:
    if not isinstance(annotation, str):
        return annotation is Test

    # Resolve imported names and qualified references without evaluating expressions.
    name, *attributes = annotation.strip().strip("'\"").split(".")
    value = namespace.get(name.strip())
    for attribute in attributes:
        value = inspect.getattr_static(value, attribute.strip(), None)
    return value is Test


def _collect_parameter_rows(
    case: TestCase,
    signature: inspect.Signature,
    rows: tuple[tuple[object, ...], ...],
    discovery: Discovery,
    row_label: str | None,
    location: tuple[str, int],
) -> None:
    """
    Collect each row that binds to the function and report invalid rows.
    """
    test_id = case.id
    path = case.path
    assert path is not None
    parameter_rows = []
    for index, args in enumerate(rows):
        source = next((arg for arg in args if isinstance(arg, _DataGlob)), None)
        if source is None:
            parameter_rows.append((str(index), args, None))
            continue
        try:
            if len(args) != 1:
                raise TestDataError(
                    "a test data glob must be the sole argument to param"
                )
            entries = source.entries(path)
        except TestDataError as exc:
            discovery.errors.append(
                DiscoveryError(test_id, str(exc), location=location)
            )
            continue
        for label, entry in entries:
            if source.kind == "file":
                parameter_rows.append((label, (entry,), entry))
            else:
                parameter_rows.append((label, (Case(entry),), None))

    duplicates = {
        label
        for label, count in collections.Counter(
            label for label, _, _ in parameter_rows
        ).items()
        if count > 1
    }
    reported_duplicates: set[str] = set()
    for label, args, data_file in parameter_rows:
        if row_label is not None and label != row_label:
            continue
        row_id = f"{test_id}[{label}]"
        if label in duplicates:
            if label not in reported_duplicates:
                discovery.errors.append(
                    DiscoveryError(
                        row_id,
                        "Duplicate parameter row label; use distinct glob patterns or names",
                        location=location,
                    )
                )
                reported_duplicates.add(label)
            continue
        try:
            signature.bind(*args)
        except TypeError as exc:
            discovery.errors.append(
                DiscoveryError(
                    row_id, f"Invalid parameter row: {exc}", location=location
                )
            )
        else:
            discovery.tests.append(
                dataclasses.replace(case, id=row_id, args=args, data_file=data_file)
            )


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
