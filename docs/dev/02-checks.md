---
title: Run the checks
---

Run the same checks as CI from the repository root. Each should exit 0.

```sh
uv run --locked engtest --all
uv run --locked engtest lint
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
```

Plain `uv run --locked engtest` defaults to unit tests in `tests/`.
Use `uv run --locked engtest --suite integration` for CLI scenarios.
The Tests workflow checks Python 3.11–3.15. It runs `--suite unit` on pull
requests and `--all` on pushes to `main`.

Use `cli.invoke(cli.main, ..., cwd=root, prog="engtest")` for help and saved
reports. The existing `invoke_cli` wrapper adapts this to `returncode`.
Use [`cli.run(ENGTEST, ..., cwd=root)`](../user/02-features/15-test-cli.md)
for the installed command and its failure trace. Existing `run_engtest`
tests use `returncode` and replace the whole environment when given one.

## Imports

Ruff checks production and tests for local imports (PLC0415). Import at
module level by default. Share deferred imports in a helper or a separate
module when startup or Discovery would load expensive dependencies.
For startup costs, version guards or import cycles that require a local
import, explain why and mark only that line with `# noqa: PLC0415`.

## Ruff checks for production code

In `src/`, name literal boolean arguments (FBT003), keep functions to five
parameters (PLR0913) and 20 statements (PLR0915), and drop redundant `else`
clauses after `return`, `raise`, `continue` or `break` (RET505–RET508).
Group related inputs by purpose and extract cohesive operations.
Set `max-args` and `max-statements` under `[tool.ruff.lint.pylint]` in `pyproject.toml`.

These repository rules exempt `test_*.py` and test infrastructure outside
`src/`. They run through Ruff and are separate from the default rules
bundled with `engtest lint`.

## Fix a project lint failure

| Check | What to change |
| --- | --- |
| Function length | Keep functions within 50 physical lines, including decorators, signature, docstring, comments and internal blank lines. |
| Docstrings | Give every function a nonblank docstring, including private and nested functions, methods and tests. Put opening and closing `"""` on their own lines in all docstrings. |
| Conditions | Keep each `if` or `elif` through its colon on one line. Name long conditions. Ruff uses 120 columns. |
| Test files | Group helpers, ordinary tests and failure cases under [section headings](../user/02-features/10-lint-python-source.md#choose-defaults). Omit headings for ordinary tests alone. |
| Test body length | Keep tests within 30 lines from the first statement after the docstring through the last. Internal comments and blank lines count. |
| Test layout | Separate optional Arrange, Act and Assert with one blank line. A single block must contain only assertions. |
| Test control flow | Keep `if`, `try`, `for`, `async for`, `while` and explicit `else:` clauses out of test bodies. Use parameter rows for independent cases and helpers for repeated setup. Use [`expect_error`](../user/02-features/11-expect-errors.md) to check exceptions. |
| Test assertions | Split top-level `and` conditions into separate assertions. Put expected values in parameter rows instead of using conditional expressions in assertions. |
| Temporary projects | Use `data.tempdir()` or `data.tempdir(template)`. Avoid the reserved name `temporary_project`. |
| CLI exit codes | Include captured output in direct comparisons, e.g. `assert result.returncode == 0, result.stderr + result.stdout`. |

See `[tool.engtest.lint]` in `pyproject.toml` for paths and fixture exclusions.

## Cognitive complexity

Engtest reports cognitive complexity above 9, or above 15 in `test_*.py`.
An explicit `max_complexity` overrides both limits.
Decisions cost more inside branches and loops. Alternate branches, loop jumps, boolean
operator runs and comprehension filters also add to the score.

Reduce nesting with early exits. See `src/engtest/lint/_complexity.py` for scoring.

[Follow a test run through the code](03-runner.md)
