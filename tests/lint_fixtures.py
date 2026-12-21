"""
Define fixture rules separately so discovery can skip importing the lint API.
"""

from unittest.mock import ANY

from engtest.lint import Function, check, defaults, rule
from engtest.lint._settings import load_settings
from lint.rules import cli_exit_code_message

__all__ = [
    "check",
    "cli_exit_code_message",
    "defaults",
    "inspect_source",
    "invalid_annotation",
    "load_settings",
    "require_empty_body",
    "require_short_function",
    "rule",
]


@rule
def require_empty_body(function: Function) -> None:
    """
    Check the exact body length exposed to custom rules.
    """
    assert function.body_line_count == 0


@rule
def require_short_function(function: Function) -> None:
    """
    Reject fixture functions that span more than one source line.
    """
    line_count = function.line_count
    assert line_count == 1


@rule
def inspect_source(function: Function) -> None:
    """
    Inspect exact source and Block layout for the decorated async fixture.
    """
    assert function.name == "decorated"
    assert function.line_count == 7
    assert function.source.startswith("@marker\r\nasync def decorated():")
    assert '    """Keep me in the function source."""\r\n' in function.source
    first, second = function.blocks
    assert first.statements == ("first = 1", "second = 2")
    assert first.line_count == 1
    assert first.blank_lines_before == 0
    assert first.source == "    first = 1; second = 2  # inline\r\n"
    assert not first.contains_assertion
    assert second.statements == ("assert first < second",)
    assert second.line_count == 2
    assert second.blank_lines_before == 1
    assert second.source == "    # Verify the values.\r\n    assert first < second"
    assert second.contains_assertion


def invalid_annotation(subject: object) -> None:
    """
    Supply a rule whose annotation compares equal to any supported type.
    """


invalid_annotation.__annotations__["subject"] = ANY
