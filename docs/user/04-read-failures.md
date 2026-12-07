---
title: Read and replay failures
---

A failed run starts with counts and a replay command, followed by a block for
each failing Test Case.

```text
FAIL: 127 passed, 1 failed in 1.32s
Seed: 48291
Replay: engtest --seed 48291
FAIL tests/test_cart.py::test_apply_discount
  Location: tests/test_cart.py:42
  Assertion: assert total == 90
  Expected: 90
  Actual: 100
  Trace: .engtest/runs/run-abc123/f001.json
```

With uv, run `uv run engtest --seed 48291` for this example. Keep the original
selection, working directory, Python version, and set of Test IDs to reproduce
the order. If the report shows `Replay argv`, pass those arguments to the
command individually.

For simple equality assertions, engtest shows operands when it can recover
them from source literals or bound names. A failure in a helper can also show
where the test called it. Discovery Errors appear on stderr, and collected
Test Cases still run.

[Inspect run diagnostics](05-run-diagnostics.md) · [Check exit codes](06-exit-codes.md)
