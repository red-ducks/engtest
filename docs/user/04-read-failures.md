---
title: Read and replay failures
---

For test failures and Discovery Errors, the report starts with counts and
replay instructions. Each failed Test Case has its own block.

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
the order in the report. That order also determines dispatch in a parallel run,
but worker timing can vary. To replay with a fixed execution order, use the
same Seed with `-n 0`. In `Replay argv`, the first item is the command. Pass
each remaining item as a separate argument.

For simple equality assertions, engtest shows operands when it can recover
them from source literals or bound names. A failure in a helper can also show
where the test called it. Discovery Errors appear on stderr, and collected
Test Cases still run.

[Inspect run diagnostics](05-run-diagnostics.md) · [Check exit codes](06-exit-codes.md)
