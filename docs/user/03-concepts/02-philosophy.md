---
title: Engtest philosophy
---

**Write tests as Python.** A test is a function with ordinary `assert`
statements. Use Python helpers to share setup and make inputs explicit with
parameter rows or test data files. Engtest itself has no runtime dependencies.

**Make failures inspectable.** The console report identifies the failed case
and shows the assertion when available. When Engtest can recover values from
an equality assertion, it can show the expected and actual values, including
where collections differ. Saved traces give you more detail, including
captured output and the test data paths used by a failed case.

**Make run order reproducible.** Engtest shuffles cases by default so that
order-dependent failures can surface. Reusing a run's Seed under the same
conditions reproduces its dispatch and report order. Use serial execution
when the investigation also needs a fixed execution order.

[Read and replay failures](../02-features/05-read-failures.md) ·
[Inspect run diagnostics](../02-features/06-run-diagnostics.md)
