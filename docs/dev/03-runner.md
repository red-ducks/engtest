---
title: Follow a test run through the code
---

The runner lives in `src/engtest`.

1. `cli.py` handles the Target, reads project settings through
   `configuration.py`, and chooses a Seed when shuffling is enabled.
2. `discovery.py` loads Test Files and collects Test Cases. Valid Parameter
   Rows become individual Test Cases with indexed Test IDs.
3. `execution.py` sorts Test Cases by Test ID, shuffles them when a Seed is
   present, and captures a Test Result for each invocation.
4. `diagnostics.py` writes the run manifest and JSON traces.
   `reporting.py` renders the console report from the collected results.

For changes to the output contract, start with the reporting scenarios in
`integration/cli/test_reporting.py`.

[Glossary](../GLOSSARY.md) · [Run the checks](02-checks.md)
