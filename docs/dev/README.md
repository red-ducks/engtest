# Developer docs

## Set up a checkout

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run
the following from the repository root to install the package and development
tools.

```sh
uv sync --locked
```

## Run the checks

```sh
uv run --locked engtest
uv run --locked python -m unittest discover -s integration -v
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
```

The [pull request workflow](../../.github/workflows/tests.yml) runs these checks
across the configured Python versions.

The engtest suite covers discovery, execution, and CLI scenarios that launch
the installed command in isolated projects. Run just the CLI scenarios with
`uv run --locked engtest integration/cli`.

Both CLI test suites use Python `sh` and run on POSIX systems.

The unittest suite checks the installed command independently. It includes a
smoke test and scenarios gated by the Python version or platform.

## Build the package

Run `uv build` from the repository root to build the source distribution and
wheel.

## Contribute to the docs

Use the [documentation index](../README.md) to choose where to add a page. Use
the [glossary](../GLOSSARY.md) for terms shared across both audiences.
