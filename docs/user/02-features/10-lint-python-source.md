---
title: Lint Python source
---

Run **`uv run engtest lint`** from the project root. Engtest checks Python
source without importing the files under inspection. Regular test runs skip linting.

## Run from the project root

| Command | What it checks |
| --- | --- |
| `uv run engtest lint` | Configured paths, defaulting to `.` |
| `uv run engtest lint tests/test_math.py` | Only that file, still applying exclusions |
| `uv run engtest lint --json` | Same scan with `violations` and `errors` as JSON |

[Exit codes](../04-reference/01-exit-codes.md) are 0 for clean, 1 for
violations and 2 for errors.

## Choose defaults

Engtest runs these rules alongside your project rules, even on existing projects.

| Rule | Check |
| --- | --- |
| `function_length` | At most 50 physical lines per function, including decorators and docstrings |
| `function_complexity` | Cognitive complexity at most 9, or 15 for all functions in `test_*.py` files |
| `function_docstring` | A nonblank docstring for every function, including methods and nested functions |
| `multiline_docstring` | Put opening and closing `"""` on their own lines in module, class and function docstrings. String prefixes are allowed. |
| `single_line_if_header` | Each `if` or `elif` header fits on one line |
| `no_nested_conditional_expressions` | Keep each `a if b else c` outside other conditional expressions |
| `comprehension_complexity` | At most two `for` or `async for` clauses per comprehension or generator expression. Count nested comprehensions separately. |
| `condition_complexity` | At most three operands per `if`, `elif` or `while` condition. Count through `and`, `or`, `not` and parentheses. Calls and comparisons count as one each. |
| `positional_argument_count` | At most five explicit positional arguments per call. Keywords, `*args` and `**kwargs` do not count. |
| `test_file_sections` | Group module-level functions in `test_*.py` files as described below |
| `test_body_length` | At most 30 physical lines from the first statement after any docstring through the last statement, including internal comments and blank lines |
| `arrange_act_assert` | Separate test phases with a blank line. A single block contains only assertions. |
| `no_if_in_tests` | Keep `if` statements out of tests. Comprehension filters are allowed. |
| `no_try_or_else_in_tests` | Keep `try` and explicit `else` clauses out of tests |
| `no_loops_in_tests` | Keep `for`, `async for` and `while` out of tests. Comprehensions and generator expressions are allowed. |
| `no_compound_assertions` | Split `assert a and b` into separate assertions. Alternatives such as `assert a or b` and nested conjunctions such as `assert (a and b) or c` are allowed. |
| `no_conditional_assertions` | Keep conditional expressions out of the entire asserted condition, including comparisons. They are allowed in setup and assertion messages. |

The four expression rules check module code and definitions outside `test_*.py` files.
The last seven checks apply to module-level `test_*` functions in `test_*.py` files anywhere.

Use these standalone headings in order, skipping empty groups.

1. `# --- Helpers ---` for functions without a `test_` prefix.
2. `# --- Tests ---` for ordinary tests.
3. `# --- Failures ---` for tests calling `expect_error` or `engtest.expect_error`.
   You can also put other failure checks here, such as assertions on exit codes.

Place headings before decorators. Omit all headings for ordinary tests alone.

To keep only your own rules, add this to `pyproject.toml`.

```toml
[tool.engtest.lint]
defaults = false
```

Or disable individual defaults and adjust the limits with positive integers.
An explicit `max_complexity` replaces both defaults for every file.

```toml
[tool.engtest.lint]
ignore = ["single_line_if_header"]

[tool.engtest.lint.function_length]
max_lines = 75

[tool.engtest.lint.test_body_length]
max_lines = 25

[tool.engtest.lint.function_complexity]
max_complexity = 20

[tool.engtest.lint.comprehension_complexity]
max_for_clauses = 3

[tool.engtest.lint.condition_complexity]
max_operands = 4

[tool.engtest.lint.positional_argument_count]
max_args = 6
exempt = ["print", "os.path.join"]
```

Engtest exempts local signatures with positional-only parameters or `*args`.
It checks direct function and lambda calls, local constructors and methods
called through a class name, `self` or `cls`. It does not follow aliases, infer
instance types or inspect imported code. For external APIs, list the exact
name used at the call site in `exempt`. Listing `join` won't match `os.path.join`.

Unknown names and invalid settings are errors. With no enabled rules, lint reports
that it skipped checking and exits successfully.

## Add project rules

Engtest discovers local `@rule` functions in `lint/rules.py` in function-name
order. Set `rules` to select project rules explicitly in execution order.
Both options work with defaults disabled.

```toml
[tool.engtest.lint]
rules = ["lint.rules:require_docstring"]
paths = ["tests"]
exclude = ["tests/data"]
```

An explicit `rules` list must be nonempty. Paths and exclusions are literal files
or directories, relative to the working directory unless absolute. Recursive
scans skip nested hidden directories, virtual environments and `__pycache__`.

[Write and test a rule](14-write-lint-rules.md)
