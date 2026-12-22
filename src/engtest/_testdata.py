"""
Resolve and read test data within a Test File or Data Case.
"""

import contextlib
import csv
import dataclasses
import datetime
import json
import os
import pathlib
import shutil
import stat
import tempfile
import threading
import tomllib
from abc import ABC, abstractmethod
from collections.abc import Generator
from contextvars import ContextVar
from typing import Literal, TypeAlias

JsonValue: TypeAlias = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
TomlValue: TypeAlias = (
    str
    | int
    | float
    | bool
    | datetime.date
    | datetime.time
    | datetime.datetime
    | list["TomlValue"]
    | dict[str, "TomlValue"]
)
_DataPath = str | pathlib.Path


class TestDataError(ValueError):
    """
    A test data request could not be resolved or read.
    """


_active_module: ContextVar[pathlib.Path | None] = ContextVar("engtest_data_module", default=None)
_accessed_files: ContextVar[dict[str, None] | None] = ContextVar("engtest_data_files", default=None)


@dataclasses.dataclass
class _TemporaryDirectories:
    cleanup: contextlib.ExitStack
    lock: threading.Lock = dataclasses.field(default_factory=threading.Lock)
    active: bool = True


_temporary_directories: ContextVar[_TemporaryDirectories | None] = ContextVar(
    "engtest_temporary_directories", default=None
)


@contextlib.contextmanager
def test_data_context(module: pathlib.Path | None) -> Generator[dict[str, None]]:
    """
    Set the active Test File and return its ordered record of accessed data.
    """
    files: dict[str, None] = {}
    module_token = _active_module.set(module)
    files_token = _accessed_files.set(files)
    directories_token = _temporary_directories.set(None)
    try:
        yield files
    finally:
        _temporary_directories.reset(directories_token)
        _accessed_files.reset(files_token)
        _active_module.reset(module_token)


@contextlib.contextmanager
def temporary_data_context() -> Generator[None]:
    """
    Keep temporary Test Data directories alive until the current Test Case ends.
    """
    with contextlib.ExitStack() as cleanup:
        directories = _TemporaryDirectories(cleanup)
        token = _temporary_directories.set(directories)
        try:
            yield
        finally:
            with directories.lock:
                directories.active = False
            _temporary_directories.reset(token)


def record_data_file(path: pathlib.Path | None) -> None:
    """
    Add a resolved path to the active Test Data dependency record, if present.
    """
    if path is None:
        return
    files = _accessed_files.get()
    if files is not None:
        files[str(path)] = None


def _data_error(requested: _DataPath, resolved: pathlib.Path, reason: str) -> TestDataError:
    """
    Include the requested name and resolved location in a Test Data error.
    """
    return TestDataError(f"Test data {str(requested)!r} resolved to {str(resolved)!r}: {reason}")


def _resolve(requested: _DataPath, location: pathlib.Path) -> pathlib.Path:
    """
    Resolve a data location and attribute resolution failures to the request.
    """
    try:
        return location.resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise _data_error(requested, location, str(exc)) from exc


def _relative_path(requested: _DataPath, directory: pathlib.Path) -> pathlib.Path:
    """
    Reject anchored paths and parent traversal before accessing Test Data.
    """
    path = pathlib.Path(requested)
    if path.anchor or ".." in path.parts:
        raise _data_error(
            requested,
            _resolve(requested, directory / path),
            "use a relative path within the test data directory without '..'",
        )
    return path


def _checked_root(requested: _DataPath, directory: pathlib.Path) -> pathlib.Path:
    """
    Require the resolved Test Data root to be an existing directory.
    """
    root = _resolve(requested, directory)
    try:
        mode = root.stat().st_mode
    except FileNotFoundError as exc:
        raise _data_error(requested, root, "test data directory does not exist") from exc
    except OSError as exc:
        raise _data_error(requested, root, str(exc)) from exc
    if not stat.S_ISDIR(mode):
        raise _data_error(requested, root, "expected a test data directory")
    return root


def _within_root(requested: _DataPath, location: pathlib.Path, root: pathlib.Path) -> pathlib.Path:
    """
    Resolve a data location and require it to stay within the canonical root.
    """
    path = _resolve(requested, location)
    if not path.is_relative_to(root):
        raise _data_error(requested, path, f"location is outside test data directory {str(root)!r}")
    return path


def _copy_data(requested: _DataPath, source: pathlib.Path, destination: pathlib.Path) -> None:
    """
    Recursively copy regular Test Data and record each source file dependency.
    """
    entry = source.lstat()
    mode = entry.st_mode
    junction_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)
    if junction_tag is not None and getattr(entry, "st_reparse_tag", None) == junction_tag:
        raise _data_error(requested, source, "directory junctions cannot be copied")
    if stat.S_ISDIR(mode):
        destination.mkdir(exist_ok=True)
        destination.chmod(0o700)
        for child in sorted(source.iterdir()):
            _copy_data(requested, child, destination / child.name)
    elif stat.S_ISREG(mode):
        record_data_file(source)
        shutil.copyfile(source, destination)
        destination.chmod((mode & 0o777) | stat.S_IRUSR | stat.S_IWUSR)
    else:
        raise _data_error(requested, source, "expected a regular file or directory")


class _DataDirectory(ABC):
    @abstractmethod
    def _root(self, requested: _DataPath) -> pathlib.Path:
        """
        Return the directory for a data request.
        """

    def _resolve_path(self, name: _DataPath) -> pathlib.Path:
        """
        Resolve a named entry inside this loader's Test Data directory.
        """
        directory = self._root(name)
        relative = _relative_path(name, directory)
        root = _checked_root(name, directory)
        return _within_root(name, root / relative, root)

    def path(self, name: _DataPath) -> pathlib.Path:
        """
        Return the absolute path of an existing test data file.
        """
        path = self._resolve_path(name)
        try:
            mode = path.stat().st_mode
        except FileNotFoundError as exc:
            raise _data_error(name, path, "file does not exist") from exc
        except OSError as exc:
            raise _data_error(name, path, str(exc)) from exc
        if not stat.S_ISREG(mode):
            raise _data_error(name, path, "expected a regular file")
        record_data_file(path)
        return path

    def text(self, name: _DataPath, *, encoding: str = "utf-8") -> str:
        """
        Read a test data file as text.
        """
        with self._read_path(name) as path:
            return path.read_text(encoding=encoding)

    def bytes(self, name: _DataPath) -> bytes:
        """
        Read a test data file as raw bytes.
        """
        with self._read_path(name) as path:
            return path.read_bytes()

    def json(self, name: _DataPath) -> JsonValue:
        """
        Parse a JSON test data file.
        """
        with self._read_path(name) as path:
            return json.loads(path.read_bytes())

    def csv(self, name: _DataPath, *, encoding: str = "utf-8") -> list[dict[str, str]]:
        """
        Read CSV records using the first row as column names.
        """
        with self._read_path(name) as path:
            return _read_csv(path, encoding)

    def toml(self, name: _DataPath) -> dict[str, TomlValue]:
        """
        Parse a TOML test data file.
        """
        with self._read_path(name) as path, path.open("rb") as file:
            return tomllib.load(file)

    @contextlib.contextmanager
    def _read_path(self, name: _DataPath) -> Generator[pathlib.Path]:
        """
        Supply a checked path and attribute read or decode errors to its data name.
        """
        path = self.path(name)
        try:
            yield path
        except OSError as exc:
            raise _data_error(name, path, f"could not read file ({exc})") from exc
        except LookupError as exc:
            raise _data_error(name, path, str(exc)) from exc
        except (ValueError, csv.Error) as exc:
            raise _data_error(name, path, f"invalid contents ({exc})") from exc


def _read_csv(path: pathlib.Path, encoding: str) -> list[dict[str, str]]:
    """
    Read records keyed by unique CSV headers and reject mismatched row widths.
    """
    with path.open(encoding=encoding, newline="") as file:
        reader = csv.reader(file, strict=True)
        header = next(reader, None)
        if header is None:
            return []
        if not header or not all(header) or len(set(header)) != len(header):
            raise ValueError("CSV header must contain unique, nonempty column names")
        records = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(
                    f"CSV record ending on line {reader.line_num} has {len(row)} values, expected {len(header)}"
                )
            records.append(dict(zip(header, row, strict=True)))
        return records


@dataclasses.dataclass(frozen=True)
class Case(_DataDirectory):
    """
    A directory of related test data for one parameterized test case.
    """

    directory: pathlib.Path

    def _root(self, requested: _DataPath) -> pathlib.Path:
        """
        Use the explicit directory supplied to this data loader.
        """
        return self.directory


def _test_file(requested: _DataPath) -> pathlib.Path:
    """
    Identify the active Test File or raise an error for this data request.
    """
    module = _active_module.get()
    if module is None:
        raise TestDataError(f"Test data {str(requested)!r} requires an active Engtest Test File")
    return module


class _SharedData(_DataDirectory):
    def _root(self, requested: _DataPath) -> pathlib.Path:
        """
        Locate shared Test Data relative to the nearest enclosing tests directory.
        """
        module = _test_file(requested)
        for parent in module.parents:
            if parent.name == "tests":
                return parent / "testdata"
        raise _data_error(
            requested,
            module,
            "shared data requires a Test File under a 'tests' directory",
        )


def _row_label_root(root: pathlib.Path, pattern: pathlib.Path) -> pathlib.Path:
    """
    Return the data root extended by the pattern's leading literal directories.
    """
    for part in pattern.parent.parts:
        if any(char in part for char in "*?["):
            break
        root /= part
    return root


@dataclasses.dataclass(frozen=True)
class _DataGlob:
    pattern: str
    kind: Literal["file", "directory"]

    def entries(self, module: pathlib.Path) -> list[tuple[str, pathlib.Path]]:
        """
        Expand a local data glob into sorted Parameter Row labels and paths.
        """
        directory = module.parent / "testdata"
        pattern = _relative_path(self.pattern, directory)
        root = _checked_root(self.pattern, directory)
        matches = self._matches(root, pattern)
        label_root = _row_label_root(root, pattern)
        entries = []
        wrong_type = None
        for match in matches:
            path = _within_root(self.pattern, match, root)
            if self._expected_type(path):
                entries.append((match.relative_to(label_root).as_posix(), path))
            elif wrong_type is None:
                wrong_type = path
        if entries:
            return entries
        if wrong_type is not None:
            raise _data_error(self.pattern, wrong_type, f"glob matched no entries of type {self.kind}")
        raise _data_error(self.pattern, root / pattern, f"glob matched no {self.kind} entries")

    def _matches(self, root: pathlib.Path, pattern: pathlib.Path) -> list[pathlib.Path]:
        """
        Expand the glob consistently across Python versions in label order.
        """
        location = root / pattern
        if not pattern.parts:
            raise _data_error(self.pattern, location, "expected a nonempty glob pattern")

        glob_pattern = self.pattern
        if pattern.name == "**":
            # Make terminal ** match descendants on every supported Python version.
            glob_pattern = (pattern / "*").as_posix()
            if self.pattern.endswith((os.sep, os.altsep or os.sep)):
                glob_pattern += "/"
        try:
            return sorted(root.glob(glob_pattern), key=pathlib.Path.as_posix)
        except (ValueError, OSError) as exc:
            raise _data_error(self.pattern, location, f"could not expand glob ({exc})") from exc

    def _expected_type(self, path: pathlib.Path) -> bool:
        """
        Check the resolved entry and report inaccessible matches.
        """
        try:
            mode = path.stat().st_mode
        except OSError as exc:
            raise _data_error(self.pattern, path, str(exc)) from exc
        return stat.S_ISDIR(mode) if self.kind == "directory" else stat.S_ISREG(mode)


class _LocalData(_DataDirectory):
    shared = _SharedData()

    def _root(self, requested: _DataPath) -> pathlib.Path:
        """
        Locate local Test Data alongside the active Test File.
        """
        return _test_file(requested).parent / "testdata"

    def tempdir(self, source: _DataPath | None = None) -> pathlib.Path:
        """
        Create a writable directory for this Test Case, optionally copying local data.
        """
        directories = _temporary_directories.get()
        if directories is None:
            raise _no_temporary_directory_context()

        with directories.lock, contextlib.ExitStack() as setup:
            if not directories.active:
                raise _no_temporary_directory_context()
            base = pathlib.Path(tempfile.gettempdir()).resolve()
            directory = pathlib.Path(setup.enter_context(tempfile.TemporaryDirectory(dir=base)))
            directory.chmod(0o700)
            if source is not None:
                self._copy_into_tempdir(source, directory)
            directories.cleanup.enter_context(setup.pop_all())
            return directory

    def _copy_into_tempdir(self, source: _DataPath, directory: pathlib.Path) -> None:
        """
        Copy data into an isolated directory and reject recursive self-copy.
        """
        path = self._resolve_path(source)
        if directory.is_relative_to(path):
            raise _data_error(source, path, "temporary directory is inside the source")
        try:
            destination = directory if path.is_dir() else directory / pathlib.Path(source).name
            _copy_data(source, path, destination)
        except OSError as exc:
            raise _data_error(source, path, f"could not copy test data ({exc})") from exc

    def files(self, pattern: str) -> _DataGlob:
        """
        Supply one Path argument per matching file to a param decorator.
        """
        return _DataGlob(pattern, "file")

    def directories(self, pattern: str) -> _DataGlob:
        """
        Supply one Case argument per matching directory to a param decorator.
        """
        return _DataGlob(pattern, "directory")


def _no_temporary_directory_context() -> TestDataError:
    """
    Describe why a temporary directory cannot be created outside a Test Case.
    """
    return TestDataError("data.tempdir() requires an executing Engtest Test Case")


data = _LocalData()
