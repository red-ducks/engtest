---
title: Inspect per-test line coverage
---

Engtest automatically records which Python lines each Test Case executes in the
main thread of the process running it. This includes default and explicit worker
runs. Parallel runs store parent Discovery and each participating worker in
separate shards. Workers return observations with each completed assignment.

Open the desired run's `run.json` under `.engtest/runs/`. Its `coverage` entry
gives the resolved worker count and one of three statuses.

- **complete** covers the observed execution of a successful selection.
- **partial** retains observations from a failed, empty, or discovery-error run,
  or when a result, source observation, or compatible worker shard is missing.
- **uncollected** gives the reason no usable shard was available. An interrupted process may leave no published manifest.

For a collected run, open the sibling file named by `coverage.path`.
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
The artifact records a SHA-256 of each observed file at
export. A file rewritten during a run can have lines from its earlier contents.
Changing and restoring the trace hook inside a call can also hide execution. Paths are relative to the working directory where possible. It omits
site-packages, dist-packages, background threads and subprocesses started by tests. Cached
imports may execute only once. Missing hits cannot establish independence.
