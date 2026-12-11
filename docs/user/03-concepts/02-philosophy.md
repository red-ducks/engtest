---
title: Engtest philosophy
---

**Write tests as Python.** Use functions and plain `assert` statements.
Share setup with helpers. Keep inputs visible with parameter rows or
[test data files](../02-features/04-load-test-data.md).

**Make failures inspectable.** Start with the failing case and assertion.
For supported equality checks, Engtest shows expected and actual values
and where collections differ. [Saved traces](../02-features/06-run-diagnostics.md)
include captured output and test data paths.

**Reproduce the order.** Engtest shuffles cases to expose dependencies
between tests. [Replay the failure](../02-features/05-read-failures.md)
with the same seed, test IDs and Python version to repeat dispatch and
report order. Run serially when execution order matters.
