"""
Lint rules for engtest's own suite.
"""

import io
import tokenize
from pathlib import Path

from engtest.lint import Function, rule


@rule
def function_length(function: Function) -> None:
    """
    Limit a function to 50 physical source lines.
    """
    assert function.line_count <= 50, (
        f"Function has {function.line_count} lines, limit is 50"
    )


@rule
def arrange_act_assert(function: Function) -> None:
    """
    Require separate test phases when the test uses them.
    """
    parts = Path(function.path).parts
    if (
        function.path != "<string>"
        and parts[:1] != ("tests",)
        and parts[:2]
        != (
            "integration",
            "cli",
        )
    ):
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
    first_token = next(tokenize.generate_tokens(io.StringIO(statement).readline))
    return first_token.string == "assert"


@rule
def managed_tempdir(function: Function) -> None:
    """
    Reserve the obsolete temporary project helper name in Test Files.
    """
    path = Path(function.path)
    if not path.match("test_*.py"):
        return
    if path.parts[:1] != ("tests",) and path.parts[:2] != ("integration", "cli"):
        return

    tokens = tokenize.generate_tokens(io.StringIO(function.source).readline)
    assert not any(
        token.type == tokenize.NAME and token.string == "temporary_project"
        for token in tokens
    ), "Use data.tempdir() or data.tempdir(template) for a disposable test project"
