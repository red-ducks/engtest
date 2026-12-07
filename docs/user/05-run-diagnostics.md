---
title: Inspect run diagnostics
---

Open the `Trace` path printed for a failure. Paths are relative to the working
directory. Each run's diagnostics go in a unique directory under `.engtest/runs/`.

- `run.json` records the Target, Seed, Python version, execution order,
  replay arguments, and captured discovery output.
- `f*.json` files contain failed Test Case details, captured output, the
  traceback, and structured exception frames.
- `e*.json` files describe Discovery Errors and include the traceback when
  available.

Use the manifest to see which Test Cases ran and find their traces. For
passing tests, captured stdout and stderr are stored in the manifest.

Traces can contain local variable representations and captured text. Add
`.engtest/` to your project's Git ignore rules and review traces before
sharing them.

[Read and replay failures](04-read-failures.md)
