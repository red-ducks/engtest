---
title: Configure test order
---

engtest shuffles Test Cases by default. To run them in ascending Test ID
order, add this to `pyproject.toml` in the directory where you run engtest.

```toml
[tool.engtest]
random_order = false
```

If `[tool.engtest]` already exists, add `random_order` to that table. Set it
to `true` or remove the key to restore the default. The working directory's
configuration also applies when you pass a Target in another directory.

An explicit `--seed` shuffles Test Cases for that run. To replay a sorted
run, use the original working directory and keep `random_order = false`.

[Read and replay failures](04-read-failures.md)
