---
title: Inspect per-test coverage
---

Run `uv run engtest coverage` to inspect saved results without rerunning tests.
The report follows the latest run. For example, if your Default Suites contain
only `unit`, a plain `uv run engtest` gives you unit coverage. Run
`uv run engtest --suite integration` to see integration coverage next, or
`uv run engtest --all` for the whole project.

The heading identifies the suites. File annotations and `--test` use the same
scope. Each rerun replaces that Test ID’s lines and branches, including hits
it lost. Skipped cases keep their valid observations.

An automatic run also checks the inputs behind the saved coverage. If you
revert an edit, it can rerun the cases whose observations came from the
edited source. If the saved evidence is missing, incomplete, or too broad
to identify those cases safely, Engtest explains why it runs every case in
the current scope. An all-skipped run leaves valid coverage alone.

| Command | Result |
| --- | --- |
| `uv run engtest coverage` | Line and branch percentages by observed file |
| `uv run engtest coverage test_math.py` | Numbered source, `hit` or `missed` lines and branch destinations |

The summary includes Discovery. [Coverage minimums](09-coverage-thresholds.md) also
count unexecuted production files.

## Read the report

- **Incomplete** means the report may cover only part of the suite.
  A Target refreshes Discovery only within its scope.
- **Stale source** means a recorded source or Test Data dependency changed or
  disappeared. Engtest excludes affected cases and drops shared Discovery hits
  until refreshed.
- **Legacy run** identifies older run data when no snapshot exists.
- **A dash** means no measurable opportunities or unavailable data.
  Both percentages and annotated source require matching file contents.
  Older line-only runs lack branch data.
- **No coverage stats available** means the current scope has no usable
  saved coverage.

Engtest tracks the main thread of each participating process, including
workers. It covers the working directory and the directory of an external
target. It excludes `site-packages`, `dist-packages`, background threads
and test-created subprocesses except [opted-in Python scripts](15-test-cli.md#track-an-isolated-python-script).

## Run artifacts

The project Coverage Snapshot lives in `.engtest/coverage-snapshot.json`.
Default Suites and the latest explicit suite keep separate snapshots.
A suite run leaves project coverage intact.
For one run, open `.engtest/runs/<run>/run.json` and check `coverage.workers` for the resolved
count and `coverage.status` for availability.

| Status | Meaning |
| --- | --- |
| `complete` | Full suite or explicit target passed with complete observations |
| `partial` | Named suite, automatic subset, failures, discovery errors, empty run or incomplete observations |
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

Each shard includes its worker's observations and those of measured scripts. Paths are relative to the
working directory when possible. `test_scope` is `full`, `selected`, `suite` or `target`.
See `suites` in `run.json` for any Named Suites active in the run.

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

Use `engtest coverage --test 'tests/test_math.py::test_*'` to summarize saved
hits for matching Test Cases. To annotate one source for an exact row, run
`engtest coverage src/math.py --test 'tests/test_math.py::test_sum[0]'`.
Both reports exclude Discovery and read saved evidence without running tests.
