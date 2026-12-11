---
title: Follow a test run through the code
---

Start at `src/engtest/cli.py`. The CLI routes `lint` and `coverage` to
separate commands. A test run follows these steps.

| Step | Where to look |
| --- | --- |
| Parse options | `configuration.py` reads project settings. `cli.py` resolves the seed and run scope. |
| Discover cases | `discovery.py` imports files and binds rows. Each valid row becomes a test case. |
| Select work | `git_snapshot.py` captures Git state. After discovery, `selection.py` compares it with the full run baseline when eligible. |
| Run cases | `execution.py` orders cases by ID, shuffles when seeded and records results. `parallel.py` dispatches work to processes that collect their assigned files. |
| Measure coverage | `line_coverage.py` tracks discovery and execution. `coverage_branches.py` analyzes exits. `worker_coverage.py` validates worker observations. |
| Publish results | `diagnostics.py` saves the manifest, traces and available coverage. `cli.py` updates eligible baselines and calls `reporting.py` before evaluating coverage minimums. |

For console changes, start with `integration/cli/test_reporting.py`.

[Glossary](../GLOSSARY.md) · [Run the checks](02-checks.md)
