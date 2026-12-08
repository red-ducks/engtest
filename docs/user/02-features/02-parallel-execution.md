---
title: Run tests in parallel
---

By default, Engtest chooses a worker count based on the available CPUs and
the number of selected Test Cases. When it uses multiple workers, each
worker imports the test files it needs. Module globals are local to each
process.

```sh
uv run engtest -n 0
uv run engtest -n 4 tests/unit
```

Use `-n 0` to run one Test Case at a time in the original process. Use
`-n 4` to request up to four worker processes for the selected tests.

To run serially by default, add the worker setting to the `pyproject.toml`
in the working directory.

```toml
[tool.engtest]
workers = 0
```

If `[tool.engtest]` already exists, add `workers` to that table.
`-n` (also `--workers`) overrides the project setting. Use `-n auto` to
restore automatic worker selection for a run. When the resolved count is one
or zero, tests run in the original process.

[Configure test order](07-configure-test-order.md)
