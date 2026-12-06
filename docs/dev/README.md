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
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
```

The [pull request workflow](../../.github/workflows/tests.yml) runs these checks
across the configured Python versions.

## Build the package

Run `uv build` from the repository root to build the source distribution and
wheel.

## Contribute to the docs

Use the [documentation index](../README.md) to choose where to add a page. Use
the [glossary](../GLOSSARY.md) for terms shared across both audiences. See the
[documentation structure spec](../spec/documentation-structure.md) for the
initial layout.
