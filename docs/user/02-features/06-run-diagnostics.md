---
title: Inspect run diagnostics
aliases:
  - ../run-diagnostics.html
---

## Find the slowest tests

Run `uv run engtest times` from the same directory as your last run.
It shows the 10 slowest cases, including failures and individual parameter rows.
Use `uv run engtest times --limit 2` for the slowest two or `--limit 0` for all.
A terminal shows a Rich table. Redirected output looks like this.

```text
8.000 s  80.0%  test_export.py::test_archive
1.000 s  10.0%  test_sync.py::test_fetch
Total 10.000 s across 12 tests
```

The ten hidden cases still count toward the total and each percentage.
The total sums all case durations in the saved run and can exceed elapsed
time when tests run in parallel.

Times switch to seconds at one second and minutes at 60 seconds.
When automatic selection skips every case, `engtest times` shows the last
measured report and names its source run. The next run that measures any cases
supplies its own report.

For the whole suite, run `uv run engtest --all` first. To run tests in
a directory named `times`, use `uv run engtest ./times`.

## Inspect saved files

Open the report's **Trace** path from the working directory. Each run has
its own folder under `.engtest/runs/`. Start with `run.json` for the whole run.

| File | What to look for |
| --- | --- |
| `run.json` | Target, seed, worker setting, Python version, replay arguments, discovery output, case order and trace filenames |
| `f001.json`, … | Failed case, assertion, output, [commands](15-test-cli.md), traceback and exception frames |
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
