---
title: Set up a development checkout
---

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
use Python 3.11 or newer. From the repository root, install engtest and
its development tools from the lockfile.

```sh
uv sync --locked
uv run --locked engtest --help
```

To build the source distribution and wheel in `dist/`, run `uv build`.

[Run the checks](02-checks.md) · [Build the documentation](04-build-docs.md)
