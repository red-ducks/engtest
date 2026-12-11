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

The lint command limits functions in source, lint helpers, and tests to 50
physical lines. The count includes decorators, signatures, docstrings,
comments, and blank lines within the function. Python fixture directories
are excluded.

The same command checks Arrange, Act, Assert in the test suite. Arrange is
optional. Leave one blank line between phases. Direct assertions can share
a single block when the test needs no separate Act.

The cognitive complexity check reports functions scoring above 22. Decisions
cost more inside branches and loops. Alternate branches, loop jumps, boolean
operator runs, and additional comprehension generators or filters also add to
the score. A simple leading return or raise guard costs only the decisions in
its condition and exit expression. Nested function definitions are scored on
their own. The check analyzes function bodies and leaves signature expressions,
decorators, nested class bodies, and lambdas outside the score.

The Tests workflow runs these checks across the configured Python versions on
pull requests and pushes to `main`.

[Follow a test run through the code](03-runner.md)
