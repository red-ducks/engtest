---
title: Benchmark engtest
---

Run from the repository root. The benchmark uses **committed HEAD** in a
temporary Git checkout. Local edits and saved test results stay out of the
measurements.

```sh
uv run --locked python scripts/benchmark.py --quick
uv run --locked python scripts/benchmark.py --output .engtest/auto.json
uv run --locked python scripts/benchmark.py -n 1 --output .engtest/serial.json
```

Each trial measures four runs with a fixed seed.

| Run | What it measures |
| --- | --- |
| Fresh | Default suites without saved results |
| Unchanged | The cost of checking the same inputs again |
| Edited | Selection and execution after a small change to a function body |
| Full | The restored project with `--all`, including integration tests |

The default is three trials. Use `--quick` for one. The table shows medians.
The JSON report defaults to `.engtest/benchmark.json` and includes individual
runs. Compare test counts and selection reasons before comparing times.

Wall time includes uv startup and reporting. Environment setup is excluded.
CPU time includes child processes and can exceed wall time. Observed counts
distinct processes, including uv. Concurrent counts the most seen at once.
The benchmark samples processes, memory and, on Windows, CPU time. It can
miss short-lived processes and peaks. Adding resident memory across processes
can count shared pages more than once.
