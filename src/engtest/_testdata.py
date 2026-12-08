"""
Resolve and read test data for an active Test File.
"""

import contextlib
import csv
import datetime
import json
import pathlib
import stat
import tomllib
from abc import ABC, abstractmethod
from collections.abc import Callable, Generator
from contextvars import ContextVar
from typing import TypeAlias, TypeVar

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
_T = TypeVar("_T")


class TestDataError(ValueError):
    """
    A test data request could not be resolved or read.
    """


_active_module: ContextVar[pathlib.Path | None] = ContextVar(
    "engtest_data_module", default=None
)


@contextlib.contextmanager
def test_data_context(module: pathlib.Path | None) -> Generator[None]:
    module_token = _active_module.set(module)
    try:
        yield
    finally:
        _active_module.reset(module_token)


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
        return path

    def text(self, name: _DataPath, *, encoding: str = "utf-8") -> str:
        """
        Read a test data file as text.
        """
        return self._load(name, lambda path: path.read_text(encoding=encoding))

    def bytes(self, name: _DataPath) -> bytes:
        """
        Read a test data file as raw bytes.
        """
        return self._load(name, pathlib.Path.read_bytes)

    def json(self, name: _DataPath) -> JsonValue:
        """
        Parse a JSON test data file.
        """
        return self._load(name, lambda path: json.loads(path.read_bytes()))

    def csv(self, name: _DataPath, *, encoding: str = "utf-8") -> list[dict[str, str]]:
        """
        Read CSV records using the first row as column names.
        """
        return self._load(name, lambda path: _read_csv(path, encoding))

    def toml(self, name: _DataPath) -> dict[str, TomlValue]:
        """
        Parse a TOML test data file.
        """
        return self._load(name, _read_toml)

    def _load(self, name: _DataPath, read: Callable[[pathlib.Path], _T]) -> _T:
        path = self.path(name)
        try:
            return read(path)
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


def _read_toml(path: pathlib.Path) -> dict[str, TomlValue]:
    with path.open("rb") as file:
        return tomllib.load(file)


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


class _LocalData(_DataDirectory):
    shared = _SharedData()

    def _root(self, requested: _DataPath) -> pathlib.Path:
        return _test_file(requested).parent / "testdata"


data = _LocalData()
