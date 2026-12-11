---
title: Lint Python source
---

Define a rule in **`lint/rules.py`**, then run **`uv run engtest lint`**
from the project root. Engtest imports the rules and parses the files under
inspection as source.

```python
from engtest.lint import Function, rule


@rule
def require_docstring(function: Function) -> None:
    """
    Require a nonblank docstring on each function.
    """
    assert function.docstring and function.docstring.strip(), "Add a docstring"
```

Use a synchronous, non-generator function with one positional parameter.
Annotate it with `Function` or `IfHeader` to select what to inspect.
A failed assertion records
one violation for that rule and object. Checking continues.

## Run from the project root

| Command | What it checks |
| --- | --- |
| `uv run engtest lint` | Configured paths, defaulting to `.` |
| `uv run engtest lint tests/test_math.py` | Only that file, still applying exclusions |
| `uv run engtest lint --json` | Same scan with `violations` and `errors` as JSON |

[Exit codes](../04-reference/01-exit-codes.md) are 0 for clean, 1 for
violations and 2 for errors.

By default, Engtest runs local `@rule` functions from `lint/rules.py` in
function-name order. To choose rules, including imports, list them in
execution order in `pyproject.toml`.

```toml
[tool.engtest.lint]
rules = ["lint.rules:require_docstring"]
paths = ["tests"]
exclude = ["tests/data"]
```

Omit `rules` for discovery. An empty rule list or no discovered rules is
an error. Paths and exclusions are literal files or directories, relative
to the working directory unless absolute. Recursive scans skip nested
hidden directories, virtual environments and `__pycache__`.

## Test a rule

Save as `test_rules.py` and run `uv run engtest test_rules.py`.

```python
from engtest.lint import check
from lint.rules import require_docstring


def test_missing_docstring():
    """
    Report a function without a docstring.
    """
    source = "def add(a, b): return a + b"

    violations = check(require_docstring, source, path="maths.py")

    assert len(violations) == 1
    assert violations[0].function == "add"
```

`check` returns violations with rule name, path, function name, one-based
line and column, message and optional assertion details. Parse errors and
exceptions other than assertion failures propagate.

## Source objects

All views are read-only and include `source` and `line_count`.

| View | Additional fields and scope |
| --- | --- |
| `Function` | `path`, `name`, `docstring` (string or `None`) and `blocks`. Source includes decorators and docstring. |
| `IfHeader` | `path`. Source spans `if` or `elif` through the colon. Violations point to the keyword with an empty function name. |
| `Block` | `statements` (tuple of source strings), `blank_lines_before` and `contains_assertion`. Access through `Function.blocks`. |

Blocks omit the leading docstring. Blank lines between immediate statements
start a block. Blank lines inside a statement stay inside it. Comment-only
lines belong to the next statement. The first block has zero preceding
blank lines. Assertions inside control flow count toward their block.
Nested functions and classes have separate scopes.
