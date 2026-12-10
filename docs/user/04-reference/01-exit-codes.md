---
title: Check exit codes
aliases:
  - ../exit-codes.html
---

| Code | Meaning |
| --- | --- |
| 0 | Help was shown, all selected cases passed, or an automatic selection found zero affected cases. Lint runs use 0 for a clean check. Test runs also require successful Discovery, saved diagnostics, and any configured coverage minimums to be met. |
| 1 | A Test Case failed without Discovery Errors, or complete coverage fell below a configured minimum, or lint found violations. |
| 2 | A Discovery Error, invalid arguments or project configuration, Python optimization, or a diagnostics write error or unevaluable coverage minimum after an otherwise successful run. Lint runs use 2 for configuration, source, or rule errors. |
| 5 | No Test Cases were collected and Discovery reported no errors. |

[Select tests](../02-features/01-select-tests.md) · [Read and replay failures](../02-features/05-read-failures.md) · [Enforce coverage minimums](../02-features/09-coverage-thresholds.md) · [Lint Python source](../02-features/10-lint-python-source.md)
