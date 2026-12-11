---
title: Inspect per-test coverage
---

Read the **latest saved run** without rerunning tests.

| Command | Result |
| --- | --- |
| `uv run engtest coverage` | Line and branch percentages by observed file |
| `uv run engtest coverage test_math.py` | Numbered source, `hit` or `missed` lines and branch destinations |

For a fresh full report, run `uv run engtest --all` first. The report
includes discovery. [Coverage minimums](09-coverage-thresholds.md) also
count unexecuted production files.

## Read the report

- **Partial run**, **Targeted run** and **Affected tests** describe the
  scope. A complete targeted run can cover just one test.
- **A dash** means no measurable opportunities or unavailable data.
  Line percentages and annotated source require matching file contents.
  Older line-only runs lack branch data.
- **No coverage stats available** means the latest run has no usable
  coverage or no run is saved.

Engtest tracks the main thread of each participating process, including
workers. It covers the working directory and the directory of an external
target. It excludes `site-packages`, `dist-packages`, background threads
and test-created subprocesses.

## Run artifacts

In `.engtest/runs/<run>/run.json`, check `coverage.workers` for the resolved
count and `coverage.status` for availability.

| Status | Meaning |
| --- | --- |
| `complete` | Full suite or explicit target passed with complete observations |
| `partial` | Automatic subset, failures, discovery errors, empty run or incomplete observations |
| `uncollected` | No usable observations. See `coverage.reason` |

Engtest saves these results before evaluating minimums. Even a run marked
`complete` can miss a minimum. An interruption can leave no manifest.

## Query one run

Run these `jq` commands beside `run.json` when `coverage.path` points to
`coverage.json`. These queries use the [parameter example](03-parameterize-tests.md).

**Lines for one Test ID, grouped by file**

```sh
jq --arg id 'test_math.py::test_add[0]' '
  .shards[].files | to_entries[] | .key as $file |
  .value.contexts["case:" + $id] // empty | {file: $file, lines: .}
' coverage.json
```

**Test IDs that reached a source line**

```sh
jq --arg file 'test_math.py' --argjson line 11 '
  [.shards[].files[$file].contexts // {} | to_entries[] |
   select((.key | startswith("case:")) and (.value | index($line))) |
   .key | ltrimstr("case:")] | unique
' coverage.json
```

Each shard holds one process's observations. Paths are relative to the
working directory when possible. `test_scope` is `full`, `selected` or `target`.

| Context | Includes |
| --- | --- |
| `discovery` | Parent imports and row expansion |
| `worker-discovery` | First collection of an assigned file in a worker |
| `case:<Test ID>` | Test, synchronous helpers and cleanup |
| `runner` | Runner work such as failure inspection |

## Branch fields

Version 2 (`branches`) retains version 1 (`lines`) context line lists
and source digests. Each file adds three fields.

| Field | Interpretation |
| --- | --- |
| `possible_branches` | Exits found in the source. `[]` means none, `null` means unknown. |
| `observed_branches` | Exits taken per context. `[]` means none. A raw context missing here lacks attribution. |
| `observed_arcs` | Physical line transitions per context. Multiline conditions can use different lines here. |

Pairs give source and destination. A negative endpoint marks entry or exit
at the corresponding code object's starting line. Hitting both lines
doesn't prove the transition occurred.

**Limits.** Engtest analyzes source bytes at export and rejects conflicting
worker digests. Earlier edits, cached imports and temporary trace-hook
changes can affect what was recorded.
