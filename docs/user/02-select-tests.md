---
title: Select tests
---

These examples use the project root as the working directory. A Target can
be a directory, a Test File, or a Test File with a `::` function pattern.

```sh
uv run engtest
uv run engtest tests/unit
uv run engtest test_math.py
uv run engtest test_math.py::test_addition
uv run engtest 'test_math.py::test_add*'
```

With no Target, engtest searches the working directory. Directory searches
find `test_*.py` files recursively and skip nested hidden directories, virtual
environments, `__pycache__`, and directory symlinks. You can select a skipped
directory explicitly.

In a function pattern, `*` matches zero or more characters. Matching is
case-sensitive. Quote Targets containing `*` so your shell passes them through.
For a matching parameterized function, engtest runs every valid row.

[Run a test with several inputs](03-parameterize-tests.md)
