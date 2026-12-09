---
title: Follow a test run through the code
---

The runner lives in `src/engtest`.

1. `cli.py` handles the Target, reads project settings through
   `configuration.py`, and chooses a Seed when shuffling is enabled.
2. `discovery.py` loads Test Files and collects Test Cases. Valid Parameter
   Rows become individual Test Cases. Explicit rows have numeric labels,
   and rows generated from Test Data use file or directory labels.
3. `execution.py` sorts Test Cases by Test ID, shuffles them when a Seed is
   present, and captures a Test Result for each invocation. For parallel runs,
   `parallel.py` dispatches Test Cases to worker processes, where each worker
   collects the files it needs and invokes the assigned cases.
4. `line_coverage.py` measures lines and arcs in the parent and workers with
   Coverage.py. `coverage_branches.py` analyzes the source bytes identified by
   the export digest. Each worker result carries a coverage checkpoint. `worker_coverage.py` validates
   these checkpoints and groups the observations by worker.
5. `diagnostics.py` writes the coverage artifact, run manifest, and JSON traces.
   `reporting.py` renders the console report from the collected results.

For changes to the output contract, start with the reporting scenarios in
`integration/cli/test_reporting.py`.

[Glossary](../GLOSSARY.md) · [Run the checks](02-checks.md)
