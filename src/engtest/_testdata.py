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
import stat
import tomllib
from abc import ABC, abstractmethod
from collections.abc import Generator
from contextvars import ContextVar
from typing import Literal, TypeAlias

JsonValue: TypeAlias = (
    str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]
)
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


_active_module: ContextVar[pathlib.Path | None] = ContextVar(
    "engtest_data_module", default=None
)
_accessed_files: ContextVar[dict[str, None] | None] = ContextVar(
    "engtest_data_files", default=None
)


@contextlib.contextmanager
def test_data_context(module: pathlib.Path | None) -> Generator[dict[str, None]]:
    files: dict[str, None] = {}
    module_token = _active_module.set(module)
    files_token = _accessed_files.set(files)
    try:
        yield files
    finally:
        _accessed_files.reset(files_token)
        _active_module.reset(module_token)


def record_data_file(path: pathlib.Path) -> None:
    files = _accessed_files.get()
    if files is not None:
        files[str(path)] = None


def _data_error(
    requested: _DataPath, resolved: pathlib.Path, reason: str
) -> TestDataError:
    return TestDataError(
        f"Test data {str(requested)!r} resolved to {str(resolved)!r}: {reason}"
    )


def _resolve(requested: _DataPath, location: pathlib.Path) -> pathlib.Path:
    try:
        return location.resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise _data_error(requested, location, str(exc)) from exc


def _relative_path(requested: _DataPath, directory: pathlib.Path) -> pathlib.Path:
    path = pathlib.Path(requested)
    if path.anchor or ".." in path.parts:
        raise _data_error(
            requested,
            _resolve(requested, directory / path),
            "use a relative path within the test data directory without '..'",
        )
    return path


def _checked_root(requested: _DataPath, directory: pathlib.Path) -> pathlib.Path:
    root = _resolve(requested, directory)
    try:
        mode = root.stat().st_mode
    except FileNotFoundError as exc:
        raise _data_error(
            requested, root, "test data directory does not exist"
        ) from exc
    except OSError as exc:
        raise _data_error(requested, root, str(exc)) from exc
    if not stat.S_ISDIR(mode):
        raise _data_error(requested, root, "expected a test data directory")
    return root


def _within_root(
    requested: _DataPath, location: pathlib.Path, root: pathlib.Path
) -> pathlib.Path:
    path = _resolve(requested, location)
    if not path.is_relative_to(root):
        raise _data_error(
            requested, path, f"location is outside test data directory {str(root)!r}"
        )
    return path


class _DataDirectory(ABC):
    @abstractmethod
    def _root(self, requested: _DataPath) -> pathlib.Path:
        """
        Return the directory for a data request.
        """

    def path(self, name: _DataPath) -> pathlib.Path:
        """
        Return the absolute path of an existing test data file.
        """
        directory = self._root(name)
        relative = _relative_path(name, directory)
        root = _checked_root(name, directory)
        path = _within_root(name, root / relative, root)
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
                    f"CSV record ending on line {reader.line_num} has {len(row)} values, "
                    f"expected {len(header)}"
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
        return self.directory


def _test_file(requested: _DataPath) -> pathlib.Path:
    module = _active_module.get()
    if module is None:
        raise TestDataError(
            f"Test data {str(requested)!r} requires an active Engtest Test File"
        )
    return module


class _SharedData(_DataDirectory):
    def _root(self, requested: _DataPath) -> pathlib.Path:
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
        directory = module.parent / "testdata"
        pattern = _relative_path(self.pattern, directory)
        root = _checked_root(self.pattern, directory)
        location = root / pattern
        if not pattern.parts:
            raise _data_error(
                self.pattern, location, "expected a nonempty glob pattern"
            )

        glob_pattern = self.pattern
        if pattern.name == "**":
            # Make terminal ** match descendants on every supported Python version.
            glob_pattern = (pattern / "*").as_posix()
            if self.pattern.endswith((os.sep, os.altsep or os.sep)):
                glob_pattern += "/"
        try:
            matches = sorted(root.glob(glob_pattern), key=pathlib.Path.as_posix)
        except (ValueError, OSError) as exc:
            raise _data_error(
                self.pattern, location, f"could not expand glob ({exc})"
            ) from exc

        label_root = _row_label_root(root, pattern)
        entries = []
        wrong_type = None
        is_expected_type = stat.S_ISDIR if self.kind == "directory" else stat.S_ISREG
        for match in matches:
            path = _within_root(self.pattern, match, root)
            try:
                mode = path.stat().st_mode
            except OSError as exc:
                raise _data_error(self.pattern, path, str(exc)) from exc
            if is_expected_type(mode):
                entries.append((match.relative_to(label_root).as_posix(), path))
            elif wrong_type is None:
                wrong_type = path
        if entries:
            return entries
        if wrong_type is not None:
            raise _data_error(
                self.pattern, wrong_type, f"glob matched no entries of type {self.kind}"
            )
        raise _data_error(
            self.pattern, location, f"glob matched no {self.kind} entries"
        )


class _LocalData(_DataDirectory):
    shared = _SharedData()

    def _root(self, requested: _DataPath) -> pathlib.Path:
        return _test_file(requested).parent / "testdata"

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


data = _LocalData()
