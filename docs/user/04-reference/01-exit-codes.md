---
title: Check exit codes
aliases:
  - ../exit-codes.html
---

| Code | Meaning |
| --- | --- |
| 0 | Help was shown, or at least one Test Case ran, all passed, Discovery reported no errors, and diagnostics were saved. |
| 1 | At least one Test Case failed and Discovery reported no errors. |
| 2 | A Discovery Error, invalid arguments or project configuration, Python optimization, or a diagnostics write error after an otherwise successful run. |
| 5 | No Test Cases were collected and Discovery reported no errors. |

[Select tests](../02-features/01-select-tests.md) · [Read and replay failures](../02-features/05-read-failures.md)
