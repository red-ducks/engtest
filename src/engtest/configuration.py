"""
Read engtest settings from pyproject.toml.
"""

import pathlib
import tomllib


def load_random_order(path: pathlib.Path) -> bool:
    """
    Read tool.engtest.random_order, defaulting to true when absent.
    """
    try:
        with path.open("rb") as file:
            project = tomllib.load(file)
    except FileNotFoundError:
        return True

    tool = project.get("tool", {})
    if not isinstance(tool, dict):
        raise TypeError("tool must be a TOML table")
    engtest = tool.get("engtest", {})
    if not isinstance(engtest, dict):
        raise TypeError("tool.engtest must be a TOML table")
    random_order = engtest.get("random_order", True)
    if not isinstance(random_order, bool):
        raise TypeError("tool.engtest.random_order must be a TOML boolean")
    return random_order
