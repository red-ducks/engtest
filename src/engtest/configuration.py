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


def load_configuration(
    path: pathlib.Path, workers_override: WorkerCount | None = None
) -> Configuration:
    """
    Read tool.engtest settings and apply any CLI worker override.
    """
    engtest = read_engtest_settings(path)
    random_order = engtest.get("random_order", True)
    if not isinstance(random_order, bool):
        raise TypeError("tool.engtest.random_order must be a TOML boolean")
    workers = (
        workers_override if workers_override is not None else engtest.get("workers")
    )
    if (
        workers is not None
        and workers != "auto"
        and (type(workers) is not int or workers < 0)
    ):
        raise ValueError(
            'tool.engtest.workers must be "auto" or a non-negative integer'
        )
    return Configuration(random_order, workers, _coverage_thresholds(engtest))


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
    raise ValueError(
        "tool.engtest.coverage.source must name a relative production directory "
        "below the project root"
    )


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
