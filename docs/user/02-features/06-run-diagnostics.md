---
title: Inspect run diagnostics
aliases:
  - ../run-diagnostics.html
---

If the report includes a `Trace` path, open it relative to the working
directory. Saved diagnostics live in a unique directory under `.engtest/runs/`.

- `run.json` records the Target, Seed, worker setting, Python version, Test
  Case order, replay arguments, and captured discovery output. The Seed is
  `null` when shuffling is disabled. The `selection` entry records the scope
  and reason. Selected runs also list inclusion reasons by Test ID.
- `coverage.json` records lines and branch exits by file and Test ID in serial and parallel runs. See
  [Inspect per-test coverage](08-line-coverage.md) for the status and queries.
- `f*.json` files contain failed Test Case details, captured output, the
  traceback, structured exception frames, and `data_files`. This field lists
  the absolute paths resolved by the test data API during the Test Case,
  including a file supplied by `data.files()`.
- `e*.json` files describe Discovery Errors and include the traceback when
  available.

The manifest lists the Test Cases that ran. It stores captured stdout and
stderr and Test Data paths for passing tests, and filenames for traces in
the same directory.

Traces can contain local variable representations and captured text. Add
`.engtest/` to your project's Git ignore rules and review traces before
sharing them.

[Read and replay failures](05-read-failures.md)
