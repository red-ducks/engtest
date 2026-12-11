---
title: Read and replay failures
aliases:
  - ../read-failures.html
---

Start with **Location** and **Assertion**. Copy **Replay** to repeat the run,
or use the test ID after **FAIL** to isolate one case.

```text
FAIL: 0 passed, 1 failed in 0.03s
Seed: 48291
Replay: engtest --seed 48291 -- test_cart.py
FAIL test_cart.py::test_apply_discount
  Location: test_cart.py:3
  Assertion: assert total == 90
  Expected: 90
  Actual: 100
  Trace: .engtest/runs/run-t58hreus/f001.json
```

| Goal | Command for this example |
| --- | --- |
| Replay the file | `uv run engtest --seed 48291 -- test_cart.py` |
| Run just the failure | `uv run engtest test_cart.py::test_apply_discount` |

For `Replay argv`, use the first item as the command and pass each remaining
item as a separate argument.

## Reproduce the order

Keep the working directory, Python version, test IDs and seed unchanged.
For automatic selection, keep the checkout, baseline, environment and
worker setting too. Switching to `-n 0` can trigger a full run.

The seed fixes dispatch and report order. Worker timing varies. Use
`-n 0` with a fixed target or `--all` to investigate serial execution.

## Read a collection diff

Engtest can recover equality operands from literals and bound names.
For two dictionaries, lists or sets of the same built-in type, look for
changes by key, index or member.

```text
  Diff:
    ['items'][1]: extra item 'banana'
    ['total']: expected 10, got 12
    ['tags']: missing member 'organic', extra member 'local'
    ['currency']: missing key with expected value 'GBP'
```

List diffs align matching items. Missing items use expected indices.
Extras and replacements use actual indices. The console shows up to ten
entries. Open **Trace** for the rest.

**Called from** points back to a helper's caller. Discovery errors go to
stderr. Valid cases still run.

[Inspect run diagnostics](06-run-diagnostics.md) · [Check exit codes](../04-reference/01-exit-codes.md)
