"""
Keep lint dependencies out of Test File discovery.
"""


def lint_tools():
    """
    Load the rules and lint API only when a lint test runs.
    """
    from tests import lint_fixtures  # noqa: PLC0415 - importing the fixtures loads LibCST

    return lint_fixtures


def tally_source(branches: int, *, name: str = "tally") -> str:
    """
    Generate one independent decision per branch for complexity boundary tests.
    """
    return f"def {name}(items):\n    total = 0\n" + "    if items: total += 1\n" * branches
