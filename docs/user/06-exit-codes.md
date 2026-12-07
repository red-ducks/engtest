---
title: Check exit codes
---

| Code | Meaning |
| --- | --- |
| 0 | At least one Test Case ran and all passed. |
| 1 | One or more Test Cases failed. |
| 2 | Discovery failed, the command line was invalid, or diagnostics could not be saved for an otherwise successful run. |
| 5 | No Test Cases matched and Discovery completed without errors. |

Discovery Errors take precedence over Test Case failures.

[Select tests](02-select-tests.md) · [Read and replay failures](04-read-failures.md)
