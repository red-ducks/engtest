---
title: Enforce coverage minimums
---

Set either minimum in the working directory's `pyproject.toml`, then run
`uv run engtest` with no Target. Both minimums are optional numbers in the
range 0 through 100. Each is compared using its exact value, and equality passes.

```toml
[tool.engtest.coverage]
source = "src"
min_line = 85
min_branch = 70.5
```

Choose a production directory below the working directory. Engtest measures its
regular `.py` files recursively, including modules that never run. It skips
hidden entries, symlinks, `__pycache__`, `site-packages`, `dist-packages`, and
directories with `pyvenv.cfg`.

Line coverage uses executable statements. Branch coverage uses reportable
exits from decisions. Both count unique hits across all collected contexts in
the main thread of each process, using Coverage.py's source exclusions.

A missed minimum exits `1` and shows the count and the required percentage.
A passing test run exits `2` if a requested minimum cannot be evaluated, for
example due to a Target, incomplete observations, changed source, or zero
measurable opportunities. Test failures, Discovery Errors, and empty runs keep
their usual exit codes and diagnostics.

[Inspect per-test coverage](08-line-coverage.md) · [Check exit codes](../04-reference/01-exit-codes.md)
