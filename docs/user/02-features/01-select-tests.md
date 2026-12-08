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

[Run tests in parallel](02-parallel-execution.md) ·
[Run a test with several inputs](03-parameterize-tests.md)
