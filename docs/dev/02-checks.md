---
title: Run the checks
---

Run these commands from the repository root.

```sh
uv run --locked engtest
uv run --locked python -m unittest discover -s integration -v
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
```

The engtest suite covers Discovery, execution, and the installed CLI. To run
only its CLI scenarios, use `uv run --locked engtest integration/cli`.

The separate unittest suite exercises the installed CLI independently.
Both CLI suites use Python `sh` on POSIX. Some scenarios are gated on Python
version or platform.

The pull request workflow runs these checks across the configured Python
versions.

[Follow a test run through the code](03-runner.md)
