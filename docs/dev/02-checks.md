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

The lint command requires each `if` and `elif` header through its colon to
fit on one physical line. Extract long conditions into named expressions.
Ruff formats Python with a line length of 120.

The lint command also limits functions in source, lint helpers, and tests to 50
physical lines. The count includes decorators, signatures, docstrings,
comments, and blank lines within the function. Python fixture directories
are excluded.

Every function definition in the lint scope needs a nonblank Python docstring.
This includes private, async, and nested functions, methods, tests, overloads,
and interface stubs. Describe the function's contract or the test's intended
behavior. Start the text on the line after the opening triple quotes.

The same command checks Arrange, Act, Assert in the test suite. Arrange is
optional. Leave one blank line between phases. Direct assertions can share
a single block when the test needs no separate Act.

The Tests workflow runs these checks across the configured Python versions on
pull requests and pushes to `main`.

[Follow a test run through the code](03-runner.md)
