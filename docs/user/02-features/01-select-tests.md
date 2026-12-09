---
title: Select tests
aliases:
  - ../select-tests.html
---

These examples use the project root as the working directory. A Target can
be a directory, a Test File, or a Test File with a `::` function pattern
and optional row label.

```sh
uv run engtest
uv run engtest --all
uv run engtest tests/unit
uv run engtest test_math.py
uv run engtest test_math.py::test_addition
uv run engtest 'test_math.py::test_add*'
uv run engtest 'test_math.py::test_addition[0]'
```

With no Target, engtest discovers tests in the working directory. At the Git
worktree root, it compares tracked and non-ignored untracked files with the
last successful full run. This includes committed, staged, and unstaged edits,
deleted files, and both sides of a rename. A full run can record local edits.

Engtest runs Test Cases that reached changed source files, cases from edited
Test Files, and new cases or cases with uncertain evidence. The report gives
the selection count, and the run manifest records the reason for each included
Test ID. Zero affected cases is a successful result.

Engtest runs the full suite when history is unavailable or the change could
affect the suite broadly. Examples include configuration and data edits, new
modules with import-time setup, and changes to code executed during Discovery.
Configured coverage minimums also require a full run.
Use `--all` to run the whole suite deliberately. A Target always runs the cases
it matches.

Directory searches find `test_*.py` files recursively and skip nested hidden
directories, virtual environments, `__pycache__`, `testdata` directories,
and directory symlinks. You can select a skipped directory explicitly.

In a function pattern, `*` matches zero or more characters. Matching is
case-sensitive. Quote Targets containing `*` so your shell passes them through.
For a matching parameterized function, Engtest runs every valid row by
default. Append `[label]` to select an exact row. Quote targets containing
brackets as well.

[Run tests in parallel](02-parallel-execution.md) ·
[Run a test with several inputs](03-parameterize-tests.md)
