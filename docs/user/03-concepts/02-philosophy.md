---
title: Engtest philosophy
---

**Keep the scenario visible.** You should be able to tell why a test
expects its result without opening a setup helper. That’s the idea behind
DAMP tests (Descriptive and Meaningful Phrases).

If only paid orders qualify for a refund, `make_order(status="paid")`
shows why the test expects a refund. `setup_order()` leaves you guessing.
Let the helper build the order. Keep facts that change the outcome visible
at the call site. For larger inputs, use parameter rows or
[test data files](../02-features/04-load-test-data.md).

**Write tests as Python.** Use synchronous functions and plain `assert`
statements. You choose the scenario. Engtest handles collection, isolation,
cleanup and diagnostics. A context manager can make it clear how long a
resource is available and clean it up automatically.

**Make failures inspectable.** Start with the failing case and assertion.
For supported equality checks, Engtest shows expected and actual values
and where collections differ. [Saved traces](../02-features/06-run-diagnostics.md)
include captured output and test data paths.

**Reproduce the order.** Engtest shuffles cases to expose dependencies
between tests. [Replay the failure](../02-features/05-read-failures.md)
with the same seed, test IDs and Python version to repeat dispatch and
report order. Run serially when execution order matters.
