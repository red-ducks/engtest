---
title: Enforce coverage minimums
---

Add a source directory and at least one minimum to the working directory's
`pyproject.toml`. Run **`uv run engtest --all`**. With minimums enabled,
`uv run engtest` also runs the full suite when no Default Suites are configured.
A Named Suite run reports that it skipped the project coverage minimums. Use
`--all` to evaluate them with suite defaults configured.

```toml
[tool.engtest.coverage]
source = "src"
min_line = 85
min_branch = 70.5
```

Both minimums accept numbers from 0 to 100. Engtest compares the exact
percentage across the source tree. Equality passes.

| After tests pass | Exit |
| --- | --- |
| All configured minimums met | 0 |
| Below a minimum | 1 |
| Explicit target, incomplete data, changed source or no measurable lines or branches for a requested metric | 2 |

Failures, discovery errors and empty suites keep their
[usual exit codes](../04-reference/01-exit-codes.md).

## What counts?

Choose a relative directory below the project root. Engtest includes
regular `.py` files recursively, **even files never run**. It skips hidden
entries, symlinks, `__pycache__`, `site-packages`, `dist-packages` and
directories containing `pyvenv.cfg`.

Each executable statement or reportable branch exit counts once across
all recorded contexts, including discovery. Coverage.py source exclusions apply.

[Inspect per-test coverage](08-line-coverage.md)
