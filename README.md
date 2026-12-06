# engtest

A Python test runner project for Python 3.11 and newer.

## Development setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run
`uv sync --locked` from the checkout to install the package and development
tools. Use `uv build` to build the source distribution and wheel.

```sh
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
```
