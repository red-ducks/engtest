"""
Lint rules for engtest's own suite.
"""

import io
import tokenize
from pathlib import Path

from engtest.lint import Function, IfHeader, rule


@rule
def function_length(function: Function) -> None:
    """
    Limit a function to 50 physical source lines.
    """
    assert function.line_count <= 50, f"Function has {function.line_count} lines, limit is 50"


@rule
def single_line_if_header(header: IfHeader) -> None:
    """
    Keep the keyword, condition, and colon on one physical line.
    """
    assert header.line_count == 1, "Keep the if or elif header on one line"


@rule
def arrange_act_assert(function: Function) -> None:
    """
    Require separate test phases when the test uses them.
    """
    parts = Path(function.path).parts
    in_suite = parts[:1] == ("tests",) or parts[:2] == ("integration", "cli")
    if function.path != "<string>" and not in_suite:
        return
    if not function.name.startswith("test_"):
        return

    blocks = function.blocks
    block_count = len(blocks)
    assert block_count in (1, 2, 3)
    if block_count == 1:
        assert all(_is_assertion(statement) for statement in blocks[0].statements)
        return

    for block in blocks[1:]:
        blank_lines_before = block.blank_lines_before
        assert blank_lines_before == 1
    assert blocks[-1].contains_assertion


def _is_assertion(statement: str) -> bool:
    """
    Recognize a statement beginning with the assert keyword.
    """
    first_token = next(tokenize.generate_tokens(io.StringIO(statement).readline))
    return first_token.string == "assert"
