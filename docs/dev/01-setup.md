---
title: Set up a development checkout
---

Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
Use Python 3.11+ and run these commands from the repository root.

```sh
uv sync --locked
uv run --locked engtest --help
```

Expect the CLI usage and options. The lockfile supplies the project and
development tools. To create a wheel and source distribution in `dist/`,
run `uv build`.

[Run the checks](02-checks.md) · [Build the documentation](04-build-docs.md)
