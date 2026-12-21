---
title: Write lint rules
---

Define a rule in **`lint/rules.py`**. [Run lint](10-lint-python-source.md) to check your project.
This example illustrates how the bundled docstring check works.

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
| `Function` | `path`, `name`, `docstring` (string or `None`), `blocks` and `body_line_count`. Source includes decorators and docstring. |
| `IfHeader` | `path`. Source spans `if` or `elif` through the colon. Violations point to the keyword with an empty function name. |
| `Block` | `statements` (tuple of source strings), `blank_lines_before` and `contains_assertion`. Access through `Function.blocks`. |

`body_line_count` spans the first through last statement after any docstring.
A docstring alone leaves zero lines.

Blocks omit the leading docstring. Blank lines between immediate statements
start a block. Blank lines inside a statement stay inside it. Comment-only
lines belong to the next statement. The first block has zero preceding
blank lines. Assertions inside control flow count toward their block.
Nested functions and classes have separate scopes.
