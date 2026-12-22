# engtest

[![PyPI version](https://img.shields.io/pypi/v/engtest)](https://pypi.org/project/engtest/)
[![Python versions](https://img.shields.io/pypi/pyversions/engtest)](https://pypi.org/project/engtest/)
[![CI](https://github.com/red-ducks/engtest/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/red-ducks/engtest/actions/workflows/tests.yml?query=branch%3Amain+event%3Apush)
[![Documentation](https://img.shields.io/badge/docs-user%20guide-blue)](https://red-ducks.github.io/engtest/)
[![Built with uv](https://img.shields.io/badge/built%20with-uv-DE5FE9?logo=uv)](https://docs.astral.sh/uv/)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](https://github.com/red-ducks/engtest/blob/main/LICENSE)

Engtest is a Python test runner that finds `test_*` functions in `test_*.py`
files. Write checks with plain `assert` statements, use `@param` to try
multiple inputs, and replay failures with the seed Engtest reports.

## Quickstart

From a [uv](https://docs.astral.sh/uv/) project using Python 3.11 or later,
install Engtest as a development dependency.

```sh
uv add --dev engtest
```

Save this example as `test_names.py`. Each `@param` row creates one test case.

```python
from engtest import param


@param("Ada", "Ada")
@param("  Grace  ", "Grace")
def test_strip_name(raw, expected):
    """Remove surrounding whitespace from a name."""
    assert raw.strip() == expected
```

Run the file. Both cases should pass.

```sh
uv run engtest test_names.py
```

## Common commands

| Command | What it does |
| --- | --- |
| `uv run engtest` | Run tests affected by your changes when possible |
| `uv run engtest --all` | Run the full suite |
| `uv run engtest times` | Show the 10 slowest cases |
| `uv run engtest coverage` | Inspect test coverage |

## Documentation

- [Run your first test](https://red-ducks.github.io/engtest/user/quickstart.html)
- [Choose inputs and writable workspaces](https://red-ducks.github.io/engtest/user/features/write-tests.html)
- [Set up a development checkout](https://red-ducks.github.io/engtest/dev/setup.html)
