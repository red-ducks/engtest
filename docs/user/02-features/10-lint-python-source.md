---
title: Lint Python source
---

Write structural and formatting checks as ordinary Python functions. Engtest
reads the source without importing the files under inspection.

```python
# lint/rules.py
import io
import tokenize

from engtest.lint import Function, rule


@rule
def arrange_act_assert(function: Function) -> None:
    if not function.name.startswith("test_"):
        return

    blocks = function.blocks
    assert len(blocks) in (1, 2, 3)
    if len(blocks) == 1:
        assert all(is_assertion(statement) for statement in blocks[0].statements)
        return

    for block in blocks[1:]:
        assert block.blank_lines_before == 1
    assert blocks[-1].contains_assertion


def is_assertion(statement: str) -> bool:
    first_token = next(tokenize.generate_tokens(io.StringIO(statement).readline))
    return first_token.string == "assert"
```

This test passes the three-phase layout check.

```python
def test_addition():
    number = 10
    increment = 5

    result = add(number, increment)

    assert result == 15
```

Arrange is optional. Put one blank line between Act and Assert when they
are separate. A direct check can use a single block of `assert` statements.

```python
from pathlib import Path


def test_file_parameter(path: Path) -> None:
    assert path.read_text(encoding="utf-8").strip() == path.stem
```

Give the rule one positional parameter annotated with `Function` or `IfHeader`.
The annotation selects which source objects the rule checks. Engtest records
one violation per failing rule and source object, then continues checking
the rest. Equality assertions comparing variables or literals can include
expected and actual values.

## Run from the project root

Define rules in `lint/rules.py` in the working directory and run `engtest lint`.
By default, Engtest loads this file and runs every `@rule` function defined
there in function-name order. Imported rules are available through explicit
`module:function` references.

Add `rules` to `pyproject.toml` to choose which rules run and in what order.
The list can reference any importable rule module. An empty list or a default
search that finds no rules exits with code 2.

```toml
[tool.engtest.lint]
rules = ["lint.rules:arrange_act_assert"]
paths = ["tests"]
exclude = ["tests/data"]
```

Omit `rules` to use discovery with the same paths and exclusions. Paths and
exclusions are literal file or directory paths, relative to the working
directory by default. The default scan path is `.`. Recursive scans skip
hidden directories, virtual environments, and `__pycache__`.

Use `engtest lint tests/test_math.py` to override `paths` for one run.
Exclusions still apply. Use `engtest lint --json` for structured findings.
Exit codes are 0 for a clean run, 1 for violations, and 2 for configuration,
source, or rule errors.

## Test a rule

```python
from engtest.lint import check
from lint.rules import arrange_act_assert


def test_missing_blank_lines() -> None:
    """
    Report a test whose phases run together.
    """
    source = "def test_addition():\n    result = add(10, 5)\n    assert result == 15\n"

    violations = check(arrange_act_assert, source)

    assert len(violations) == 1
```

`check` returns a list of violations with their rule name, path, function
name, one-based line and column, optional assertion details, and message.
Pass `path="example.py"` to label an in-memory example. Parse errors and
exceptions other than assertion failures propagate to the caller.

## Source objects

- `Function` exposes `name`, `line_count`, `blocks`, `source`, `path`, and
  `docstring`. The docstring is the original string value, or `None` when
  the function has no docstring.
  Its source includes decorators and the docstring. The path is the displayed
  filename or the label supplied to `check`.
- `Block` exposes `statements` as a tuple of Python source strings,
  `line_count`, `blank_lines_before`, `contains_assertion`, and `source`.
- `IfHeader` exposes `source`, `line_count`, and `path` for each `if` and
  `elif` statement. Its source starts at the keyword and ends at the header's
  colon. Violations point to the keyword and have an empty function name.

Source objects are read-only.

Blocks group consecutive statements in the immediate body. A blank line
between statements starts a new block. Blank lines inside multiline
expressions, strings, or nested statements stay inside their statement.
Comment-only lines belong to the following statement and count toward the
block's source length. Only blank lines contribute to `blank_lines_before`,
which is zero for the first block. A leading docstring is omitted from the
blocks. An `assert` inside control flow counts for its block. Assertions
inside nested functions or classes stay in their own scope.
