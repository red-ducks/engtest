---
title: Run tests in parallel
---

Engtest defaults to automatic worker selection. Use `-n` or `--workers`
to override it for one run.

| Command | Execution |
| --- | --- |
| `uv run engtest -n 0` | Serial, in the original process |
| `uv run engtest -n 4 tests/unit` | Up to four workers for this directory |
| `uv run engtest -n auto` | Choose automatically, up to four workers |

Automatic mode uses recent timings for the selected cases. Quick runs
stay serial. A large `--all` can start in parallel even without timings.
Engtest uses at most one worker per available CPU and keeps cases from
the same file together to reuse imports.

Use a numeric count to spread one file across workers or request more
than four. Engtest caps workers at the number of selected cases and at
61 on Windows.
Zero or one runs in the original process. With multiple workers, each
process imports the test files it needs and has its own module globals.

## Set a project default

In the working directory's `pyproject.toml`, add `workers` to the existing
table or create it.

```toml
[tool.engtest]
workers = 0
```

Use `"auto"` or a nonnegative integer. Changing this setting can trigger
a [full run](01-select-tests.md).

[Configure test order](07-configure-test-order.md)
