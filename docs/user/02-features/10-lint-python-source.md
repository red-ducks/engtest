---
title: Lint Python source
---

Write structural and formatting checks as ordinary Python functions. Engtest
reads the source without importing the files under inspection.

```python
# lint/rules.py
from engtest.lint import Function, rule


@rule
def arrange_act_assert(function: Function) -> None:
    if not function.name.startswith("test_"):
        return

    block_count = len(function.blocks)
    assert block_count == 3
    before_act = function.blocks[1].blank_lines_before
    assert before_act == 1
    before_assert = function.blocks[2].blank_lines_before
    assert before_assert == 1
    assert function.blocks[2].contains_assertion
```

This test passes the three-phase layout check.

```python
def test_addition():
    number = 10
    increment = 5

    result = add(number, increment)

    assert result == 15
```

Give the rule one positional parameter annotated with `Function`.
Engtest visits functions, methods, and nested and async functions. On the
first failed assertion for a function and rule, engtest records a violation
and continues. Equality assertions comparing variables or literals can
include expected and actual values.

## Run from the project root

Place the rule in an importable module and configure it in `pyproject.toml`.

```toml
[tool.engtest.lint]
rules = ["lint.rules:arrange_act_assert"]
paths = ["tests"]
exclude = ["tests/data"]
```

`engtest lint` checks the configured paths recursively. Paths and exclusions
are literal file or directory paths, relative to the working directory by
default. The default scan path is `.`. Recursive scans skip hidden
directories, virtual environments, and `__pycache__`.

Use `engtest lint tests/test_math.py` to select a file or directory, or
`engtest lint --json` for structured findings. Exit codes are 0 for a clean
run, 1 for violations, and 2 for configuration, source, or rule errors.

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

- `Function` exposes `name`, `line_count`, `blocks`, and `source`.
  Its source includes decorators and the docstring.
- `Block` exposes `statements` as a tuple of Python source strings,
  `line_count`, `blank_lines_before`, `contains_assertion`, and `source`.
  Both source objects are read-only.

Blocks group consecutive statements in the immediate body. A blank line
between statements starts a new block. Blank lines inside multiline
expressions, strings, or nested statements stay inside their statement.
Comment-only lines belong to the following statement and count toward the
block's source length. Only blank lines contribute to `blank_lines_before`,
which is zero for the first block. A leading docstring is omitted from the
blocks. An `assert` inside control flow counts for its block. Assertions
inside nested functions or classes stay in their own scope.
