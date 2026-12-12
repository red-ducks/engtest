---
title: Select tests
aliases:
  - ../select-tests.html
---

Run from the project root. Choose at most one of a Target, `--suite NAME`, or `--all`.

| Run | Command |
| --- | --- |
| Affected cases when possible | `uv run engtest` |
| Entire suite | `uv run engtest --all` |
| Every case in a named suite | `uv run engtest --suite integration` |
| Directory and its subdirectories | `uv run engtest tests/unit` |
| [Quickstart](../01-quickstart.md) file | `uv run engtest test_math.py` |
| One function | `uv run engtest test_math.py::test_addition` |
| Functions starting with `test_add` | `uv run engtest 'test_math.py::test_add*'` |
| First [parameter row](03-parameterize-tests.md) of `test_add` | `uv run engtest 'test_math.py::test_add[0]'` |

Quote patterns and brackets. Function names are case-sensitive. `*` matches
zero or more characters. Omit `[label]` for all rows. A label must match exactly.

## Name suites by directory

```toml
[tool.engtest]
default-suites = ["unit"]

[tool.engtest.suites]
unit = ["tests/unit", "tests/shared"]
integration = ["tests/integration"]
```

Each name maps to one or more existing project-relative directories. Suite paths
cannot traverse symlinks. Overlapping directories contribute each Test File once.

Plain `engtest` selects affected cases in the Default Suites when it has usable
full-project evidence. Otherwise it runs every case in those defaults. List more
names to combine suites, or omit `default-suites` for project-wide selection.
An explicit suite or Target overrides the defaults. `--all` runs the full project,
including tests outside named suites.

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

A passing full project run with complete observations and stable files and
environment can refresh `.engtest/selection-baseline.json`. Named Suite runs use
that evidence without replacing it.

Expect a run of every case in the current scope without a usable baseline,
outside the Git root, or after changes to the environment, configuration, data
or import-time code. Project coverage minimums require a full project run.

[Run tests in parallel](02-parallel-execution.md)
