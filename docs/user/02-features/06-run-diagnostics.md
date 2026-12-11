---
title: Inspect run diagnostics
aliases:
  - ../run-diagnostics.html
---

Open the report's **Trace** path from the working directory. Each run has
its own folder under `.engtest/runs/`. Start with `run.json` for the whole run.

| File | What to look for |
| --- | --- |
| `run.json` | Target, seed, worker setting, Python version, replay arguments, discovery output, case order and trace filenames |
| `f001.json`, … | Failed case, assertion, captured output, traceback and exception frames |
| `e001.json`, … | Discovery error, location and traceback when available |
| `coverage.json` | Lines and branches by file and test ID, when collected |

## Find a specific detail

- **Why a case ran** — Check `selection.mode`, `reason` and, for automatic
  selections, `included` by test ID.
- **Output and inputs** — Find `stdout`, `stderr` and `data_files` in
  `tests` for passes or the case trace for failures. Paths include files
  supplied by `data.files()`.
- **Replay** — Use `replay_args` after `engtest`. A `null` seed means
  shuffling was off.
- **Missing coverage** — Check [coverage status](08-line-coverage.md#run-artifacts)
  and `coverage.reason`.

**Before sharing**, review captured text and local variables for sensitive
values. Add `.engtest/` to `.gitignore`.

[Read and replay failures](05-read-failures.md)
