---
title: Run the checks
---

Run these commands from the repository root.

```sh
uv run --locked engtest --all
uv run --locked engtest lint
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
```

The engtest suite covers Discovery, execution, and the installed CLI. To run
only its CLI scenarios, use `uv run --locked engtest integration/cli`.

The lint command applies Arrange, Act, Assert to the suite. The project rule
lists the existing exceptions by function name with their reasons. Python
fixture directories are excluded from this check.

The Tests workflow runs these checks across the configured Python versions on
pull requests and pushes to `main`.

[Follow a test run through the code](03-runner.md)
