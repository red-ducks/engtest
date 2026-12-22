"""
Keep lint dependencies out of Test File discovery.
"""


def lint_tools():
    """
    Load the rules and lint API only when a lint test runs.
    """
    from tests import lint_fixtures  # noqa: PLC0415 - importing the fixtures loads LibCST

    return lint_fixtures
