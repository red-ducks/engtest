---
title: Select tests
---

Run engtest from the project root. A Target can be a directory, a test file,
or a test file with a function name or pattern.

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

Quote targets with `*` so your shell passes them through. The wildcard matches
zero or more characters, matching is case-sensitive, and every valid Parameter
Row of a matching function runs.

[Run a test with several inputs](03-parameterize-tests.md)
