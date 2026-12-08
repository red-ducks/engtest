---
title: Select tests
---

These examples use the project root as the working directory. A Target can
be a directory, a Test File, or a Test File with a `::` function pattern
and optional row label.

```sh
uv run engtest
uv run engtest tests/unit
uv run engtest test_math.py
uv run engtest test_math.py::test_addition
uv run engtest 'test_math.py::test_add*'
uv run engtest 'test_math.py::test_addition[0]'
```

With no Target, engtest searches the working directory. Directory searches
find `test_*.py` files recursively and skip nested hidden directories, virtual
environments, `__pycache__`, `testdata` directories, and directory symlinks. You can select a skipped
directory explicitly.

In a function pattern, `*` matches zero or more characters. Matching is
case-sensitive. Quote Targets containing `*` so your shell passes them through.
For a matching parameterized function, Engtest runs every valid row by
default. Append `[label]` to select an exact row. Quote targets containing
brackets as well.

Engtest runs Test Cases in separate worker processes by default. It chooses
the worker count from the available CPUs and the number of selected cases.
Each worker imports the test files it needs, so module globals are local to
each process. Use `-n 0` for tests that need to share process state or run
one at a time.

```sh
uv run engtest -n 0
uv run engtest -n 4 tests/unit
```

To disable parallel execution by default for a project, add this to the
`pyproject.toml` in the working directory.

```toml
[tool.engtest]
workers = 0
```

If `[tool.engtest]` already exists, add `workers` to that table.
`-n` (also `--workers`) overrides the project setting. Use `-n auto` to
restore automatic worker selection for a run. With at most one worker, tests
run in the original process.

[Run a test with several inputs](03-parameterize-tests.md)
