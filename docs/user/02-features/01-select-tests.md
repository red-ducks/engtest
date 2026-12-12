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

With this configuration, the first plain `engtest` runs the unit tests.
After a successful run with complete coverage, a second unchanged run can
skip them all. A change to the execution environment triggers a fresh run
of the defaults. That run can establish a new baseline.

List more names to combine suites, or omit `default-suites` for project-wide
selection. An explicit suite or Target overrides the defaults. `--all` runs
the full project, including tests outside named suites.

## What gets skipped?

Directory searches skip nested hidden directories, virtual environments,
`__pycache__`, `testdata` and directory symlinks. Target a skipped directory
directly to search it.

## When does automatic selection run fewer tests?

At the Git worktree root, Engtest compares files with the
[baseline](../../GLOSSARY.md) for the current scope. When files, environment
and scope match complete saved results, Engtest can skip importing Test
Files and collecting coverage. It still checks for new Test Files and Test
Data directories. If you generate tests from time, network services or other
inputs outside Git and the environment, use `--all` to force fresh Discovery.

After an edit, Engtest includes cases that previously ran
code in a changed file, even in a different function. Cases in edited test
files and new or uncertain cases also run.
Cases with stale [saved coverage](08-line-coverage.md) may run after a
revert, even when the files match the baseline.
**Zero affected cases is success.** See `selection` in
[run.json](06-run-diagnostics.md) for reasons.

The comparison covers committed, staged and unstaged changes, deletions,
renames and non-ignored untracked files. It skips untracked root `.engtest/`,
`__pycache__` and `*.pyc` files.

A passing full project run with stable inputs and complete coverage refreshes
the project baseline. Default Suites can use that evidence until they establish
their own baseline. If only workers observed some Discovery code, Engtest
may run all defaults once to measure that code within the suite.
Named Suite runs leave the project baseline intact.

Expect a run of every case in the current scope without a usable baseline,
outside the Git root, or after changes to the environment, configuration, data
or import-time code. Project coverage minimums require a full project run.

[Run tests in parallel](02-parallel-execution.md)
