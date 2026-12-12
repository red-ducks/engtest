---
title: Check exit codes
aliases:
  - ../exit-codes.html
---

| Code | Test run | `engtest lint` |
| --- | --- | --- |
| **0** | Tests and required checks passed, or automatic selection found no affected cases | Clean |
| **1** | A case failed or coverage fell below a minimum | Violations |
| **2** | Discovery, configuration or command error, or required diagnostics or coverage unavailable after a pass | Configuration, source, rule or command error |
| **5** | Discovery finished without errors but collected no cases | Unused |

- **0 vs 5** — Skipping all known cases succeeds. A valid pattern that matches
  nothing exits 5. A missing target exits 2.
- **Multiple problems** — Discovery errors take precedence over failures.
  A diagnostics write error or an unevaluable minimum preserves an existing
  nonzero test result.
- **Assertions** — Tests and lint reject optimized Python (`-O`) with code 2.
- **Line counts** — `engtest lines` exits 0 for complete reports and 2 for invalid input or partial reports.
- **Reports** — Help, `engtest times` and `engtest coverage` exit 0 for valid
  requests, even when saved results are unavailable.

[Select tests](../02-features/01-select-tests.md) ·
[Read and replay failures](../02-features/05-read-failures.md) ·
[Coverage minimums](../02-features/09-coverage-thresholds.md) ·
[Lint Python source](../02-features/10-lint-python-source.md)
