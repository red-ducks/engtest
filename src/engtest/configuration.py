"""
Read engtest settings from pyproject.toml.
"""

import dataclasses
import pathlib
import tomllib
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

WorkerCount = int | Literal["auto"]


@dataclasses.dataclass(frozen=True)
class CoverageThresholds:
    source: pathlib.Path
    min_line: Decimal | None
    min_branch: Decimal | None


@dataclasses.dataclass(frozen=True)
class Configuration:
    random_order: bool = True
    workers: WorkerCount | None = None
    coverage: CoverageThresholds | None = None
    suites: dict[str, tuple[pathlib.Path, ...]] = dataclasses.field(default_factory=dict)
    default_suites: tuple[str, ...] = ()

    def suite_directories(self, names: tuple[str, ...]) -> tuple[pathlib.Path, ...]:
        """
        Resolve named suites to unique directory roots.
        """
        for name in names:
            if name not in self.suites:
                available = ", ".join(repr(name) for name in sorted(self.suites)) or "none configured"
                raise ValueError(f"unknown suite {name!r} (available suites: {available})")
        return tuple(dict.fromkeys(path for name in names for path in self.suites[name]))


def load_configuration(path: pathlib.Path, workers_override: WorkerCount | None = None) -> Configuration:
    """
    Read tool.engtest settings and apply any CLI worker override.
    """
    engtest = read_engtest_settings(path)
    random_order = engtest.get("random_order", True)
    if not isinstance(random_order, bool):
        raise TypeError("tool.engtest.random_order must be a TOML boolean")
    workers = workers_override if workers_override is not None else engtest.get("workers")
    explicit_count = workers is not None and workers != "auto"
    if explicit_count and (type(workers) is not int or workers < 0):
        raise ValueError('tool.engtest.workers must be "auto" or a non-negative integer')
    suites = _suites(engtest, path.parent.resolve())
    defaults = ()
    if "default-suites" in engtest:
        defaults = _string_list(engtest["default-suites"], "tool.engtest.default-suites")
    config = Configuration(random_order, workers, _coverage_thresholds(engtest), suites, defaults)
    config.suite_directories(defaults)
    return config


def read_engtest_settings(path: pathlib.Path) -> dict[str, Any]:
    """
    Read the shared tool.engtest table.
    """
    try:
        with path.open("rb") as file:
            project = tomllib.load(file, parse_float=Decimal)
    except FileNotFoundError:
        return {}
    except InvalidOperation as exc:
        raise ValueError("invalid TOML decimal") from exc

    tool = project.get("tool", {})
    if not isinstance(tool, dict):
        raise TypeError("tool must be a TOML table")
    engtest = tool.get("engtest", {})
    if not isinstance(engtest, dict):
        raise TypeError("tool.engtest must be a TOML table")
    return engtest


def _suites(engtest: dict[str, Any], root: pathlib.Path) -> dict[str, tuple[pathlib.Path, ...]]:
    """
    Read the mapping from suite names to directories.
    """
    table = engtest.get("suites", {})
    if not isinstance(table, dict):
        raise TypeError("tool.engtest.suites must be a TOML table")
    suites = {}
    for name, value in table.items():
        if not name.strip():
            raise ValueError("tool.engtest.suites requires nonempty suite names")
        setting = f"tool.engtest.suites.{name}"
        suites[name] = tuple(_suite_directory(root, path, setting) for path in _string_list(value, setting))
    return suites


def _string_list(value: object, setting: str) -> tuple[str, ...]:
    """
    Require a nonempty TOML array of nonempty strings.
    """
    if not isinstance(value, list) or not value or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{setting} must be a nonempty array of nonempty strings")
    return tuple(dict.fromkeys(value))


def _suite_directory(root: pathlib.Path, value: str, setting: str) -> pathlib.Path:
    """
    Require an existing project-relative directory path with no symlink components.
    """
    relative = pathlib.Path(value)
    message = f"{setting}: {value!r} must be an existing project-relative directory without symlinks"
    if relative.anchor or ".." in relative.parts:
        raise ValueError(message)
    path = root / relative
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(message) from exc
    if resolved != path or not path.is_dir():
        raise ValueError(message)
    return path


def _coverage_thresholds(engtest: dict[str, Any]) -> CoverageThresholds | None:
    """
    Validate enabled thresholds and their project-relative production directory.
    """
    table = engtest.get("coverage", {})
    if not isinstance(table, dict):
        raise TypeError("tool.engtest.coverage must be a TOML table")
    if unknown := table.keys() - {"source", "min_line", "min_branch"}:
        raise ValueError(f"unknown setting tool.engtest.coverage.{min(unknown)}")
    line = _minimum(table, "min_line")
    branch = _minimum(table, "min_branch")
    if line is None and branch is None:
        return None
    source = table.get("source")
    if isinstance(source, str) and source:
        path = pathlib.Path(source)
        if path.parts and ".." not in path.parts and not path.anchor:
            return CoverageThresholds(path, line, branch)
    raise ValueError("tool.engtest.coverage.source must name a relative production directory below the project root")


def _minimum(table: dict[str, Any], name: str) -> Decimal | None:
    """
    Read an optional finite percentage, preserving decimal precision.
    """
    value = table.get(name)
    if value is None:
        return None
    if type(value) is int or isinstance(value, Decimal):
        minimum = Decimal(value)
        if minimum.is_finite() and 0 <= minimum <= 100:
            return minimum
    raise ValueError(f"tool.engtest.coverage.{name} must be a number from 0 to 100")
