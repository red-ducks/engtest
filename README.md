# engtest

A Python test runner project for Python 3.11 and newer.

## Parameterised tests

Use `parameterise` with an input list, an expected output list, and a shared
description containing non-whitespace text. The lists must have the same length
and contain at least one pair.

```python
from engtest import parameterise


@parameterise(
    inputs=["hello", ""],
    expected_outputs=["HELLO", ""],
    description="uppercases text",
)
def test_uppercase(value: str, expected: str) -> None:
    assert value.upper() == expected


test_uppercase()
```

Calling the decorated function runs the assertions once per pair, in list
order. Failures are collected in an `ExceptionGroup` with the description
and the one-based position of each failing pair.

## Development setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run
`uv sync --locked` from the checkout to install the package and development
tools. Use `uv build` to build the source distribution and wheel.

```sh
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
uv run --locked python -m unittest discover -s tests
```
