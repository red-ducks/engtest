"""
Read engtest settings from pyproject.toml.
"""

import dataclasses
import pathlib
import tomllib
from typing import Literal

WorkerCount = int | Literal["auto"]


@dataclasses.dataclass(frozen=True)
class Configuration:
    random_order: bool = True
    workers: WorkerCount | None = None


def load_configuration(
    path: pathlib.Path, workers_override: WorkerCount | None = None
) -> Configuration:
    """
    Read tool.engtest settings and apply any CLI worker override.
    """
    try:
        with path.open("rb") as file:
            project = tomllib.load(file)
    except FileNotFoundError:
        return Configuration(workers=workers_override)

    tool = project.get("tool", {})
    if not isinstance(tool, dict):
        raise TypeError("tool must be a TOML table")
    engtest = tool.get("engtest", {})
    if not isinstance(engtest, dict):
        raise TypeError("tool.engtest must be a TOML table")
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
    return Configuration(random_order, workers)
