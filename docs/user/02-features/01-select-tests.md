---
title: Select tests
aliases:
  - ../select-tests.html
---

Run from the project root. Choose **one target** or `--all`.

| Run | Command |
| --- | --- |
| Affected cases when possible | `uv run engtest` |
| Entire suite | `uv run engtest --all` |
| Directory and its subdirectories | `uv run engtest tests/unit` |
| [Quickstart](../01-quickstart.md) file | `uv run engtest test_math.py` |
| One function | `uv run engtest test_math.py::test_addition` |
| Functions starting with `test_add` | `uv run engtest 'test_math.py::test_add*'` |
| First [parameter row](03-parameterize-tests.md) of `test_add` | `uv run engtest 'test_math.py::test_add[0]'` |

Quote patterns and brackets. Function names are case-sensitive. `*` matches
zero or more characters. Omit `[label]` for all rows. A label must match exactly.

## What gets skipped?

Directory searches skip nested hidden directories, virtual environments,
`__pycache__`, `testdata` and directory symlinks. Target a skipped directory
directly to search it.

## When does automatic selection run fewer tests?

At the Git worktree root, Engtest discovers the suite and compares files
with a [full run baseline](../../GLOSSARY.md). It includes cases that previously ran
code in a changed file, even in a different function. Cases in edited test
files and new or uncertain cases also run.
Cases with stale [saved coverage](08-line-coverage.md) may run after a
revert, even when the files match the full run baseline.
**Zero affected cases is success.** See `selection` in
[run.json](06-run-diagnostics.md) for reasons.

The comparison covers committed, staged and unstaged changes, deletions,
renames and non-ignored untracked files. It skips untracked root `.engtest/`,
`__pycache__` and `*.pyc` files.

A passing full suite with complete observations and stable files and
environment can refresh `.engtest/selection-baseline.json`.

Expect a full run without a usable baseline, outside the Git root, with
coverage minimums, or after changes to the environment, configuration,
data or import-time code.

[Run tests in parallel](02-parallel-execution.md)
