---
title: Configure test order
aliases:
  - ../configure-test-order.html
---

Engtest shuffles cases by default. Use `uv run engtest --seed 42` to
repeat the dispatch and report order for the same test IDs and Python version.

## Run in ascending test ID order

In the working directory's `pyproject.toml`, add `random_order` to the
existing table or create it.

```toml
[tool.engtest]
random_order = false
```

- Use `uv run engtest --all -n 0` with this setting to execute the full suite
  in sorted order. Parallel workers can finish out of order.
- An explicit `--seed` overrides the setting and shuffles for that run.
- Set `random_order = true` or remove the key to restore the default.

The same configuration applies to targets outside the working directory.

[Read and replay failures](05-read-failures.md)
