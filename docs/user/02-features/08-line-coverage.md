---
title: Inspect per-test coverage
---

Engtest automatically records the Python lines and paths each Test Case executes
in the main thread of the process running it. This includes default and explicit worker
runs. Parallel runs store parent Discovery and each participating worker in
separate shards. Workers return observations with each completed assignment.

Run `engtest coverage` to see line and branch percentages for each file in the
latest saved run. The table labels partial, targeted, and affected-test runs.
A dash means the percentage is unavailable or there were no measurable lines
or branches. Line percentages require source that matches the saved run.
If the latest run has no usable coverage, or no run has been saved, the command
prints `No coverage stats available`. It reads saved data without starting tests.

Run `engtest coverage path/to/file.py` to see numbered source with `hit` and
`missed` markers on executable lines. Each branch exit shows its own status
and destination, including exits from a function. The listing uses the same
saved observations as the table, including Discovery. A file must have saved
observations and match the source from that run. Older line-only runs show
line hits and report branch coverage as unavailable.

## Run artifacts

Open the desired run's `run.json` under `.engtest/runs/`. Its `coverage` entry
gives the resolved worker count and one of three statuses.

- **complete** covers the observed execution of a successful full run or
  explicit Target.
- **partial** retains observations from a failed, empty, or discovery-error run,
  an automatic selection, or a run with missing observations or worker shards.
- **uncollected** gives the reason no usable shard was available. An interrupted process may leave no published manifest.

For a collected run, open the sibling file named by `coverage.path`.
Its `test_scope` identifies a full suite, automatic selection, or explicit Target.
Only a complete and successful full run can refresh the selection baseline at
`.engtest/selection-baseline.json`.
These examples use `jq` on that file, from the run directory.

**Lines for one Test ID, grouped by file**

```sh
jq --arg id 'test_math.py::test_add[0]' '
  .shards[].files | to_entries[] | .key as $file |
  .value.contexts["case:" + $id] // empty | {file: $file, lines: .}
' coverage.json
```

**Test IDs that reached a source line**

```sh
jq --arg file 'maths.py' --argjson line 12 '
  [.shards[].files[$file].contexts // {} | to_entries[] |
   select((.key | startswith("case:")) and (.value | index($line))) |
   .key | ltrimstr("case:")] | unique
' coverage.json
```

`discovery` covers parent imports and parameter expansion. `worker-discovery`
covers each worker’s first collection of an assigned file. `case:<Test ID>`
includes synchronous helpers and cleanup. `runner` includes failure inspection.
The roots are the working directory and, for an external target, its directory.
Paths are relative to the working directory where possible. Engtest omits
`site-packages`, `dist-packages`, background threads, and subprocesses started by tests.

## Branch fields

Schema version 1 used `mode: lines` and stored per-context line lists. Schema
version 2 uses `mode: branches`, keeps the same `contexts` lists and source
digests, and adds these fields to each file record.

- `possible_branches` lists the exits Coverage.py found in the exported source.
  An empty list means zero exits. A null value means analysis was unavailable.
- `observed_branches` lists the possible exits taken by each context. An empty
  list means no exits were taken. A context in the raw arcs with no entry in
  `observed_branches` has unavailable branch attribution.
- `observed_arcs` records physical line transitions by context. Raw arcs may
  use a different line for a multiline condition than the two branch fields.

Each pair gives a source and destination. A negative endpoint marks entry to
or exit from the code object that starts at that line. An exit can be untaken
even when tests ran both adjacent lines. A partial run may be missing observations.

The SHA-256 identifies the source at export. Engtest analyzes those exact bytes
and rejects worker observations with a different digest for an already observed
path. A file rewritten before export can still have observations from its earlier
contents. Changing and restoring the trace hook inside a call can hide execution.
Cached imports may execute only once.
