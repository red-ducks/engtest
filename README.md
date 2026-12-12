# engtest

[![PyPI version](https://img.shields.io/pypi/v/engtest)](https://pypi.org/project/engtest/)
[![Python versions](https://img.shields.io/pypi/pyversions/engtest)](https://pypi.org/project/engtest/)
[![CI](https://github.com/red-ducks/engtest/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/red-ducks/engtest/actions/workflows/tests.yml?query=branch%3Amain+event%3Apush)
[![Documentation](https://img.shields.io/badge/docs-user%20guide-blue)](https://red-ducks.github.io/engtest/)
[![Built with uv](https://img.shields.io/badge/built%20with-uv-DE5FE9?logo=uv)](https://docs.astral.sh/uv/)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](https://github.com/red-ducks/engtest/blob/main/LICENSE)

Engtest runs Python functions named `test_*` in `test_*.py` files.
Use plain `assert` statements, stack `@param` for multiple inputs and
replay failures with the reported seed. Requires Python 3.11+.

## Installation

From a uv project, choose the version that matches your guide.

| Version | Install |
| --- | --- |
| [PyPI 0.1.1](https://github.com/red-ducks/engtest/blob/v0.1.1/docs/user/README.md) | `uv add --dev engtest==0.1.1` |
| [Development version](https://red-ducks.github.io/engtest/) | `uv add --dev git+https://github.com/red-ducks/engtest.git@main` |

## Documentation

- [Run your first test](https://red-ducks.github.io/engtest/user/quickstart.html)
- [Choose inputs and writable workspaces](https://red-ducks.github.io/engtest/user/features/write-tests.html)
- [Set up a development checkout](https://red-ducks.github.io/engtest/dev/setup.html)

## About engtest

On `main`, `uv run engtest` selects affected tests when possible.
Use `uv run engtest --all` for the full suite. Use
`uv run engtest times` to see the 10 slowest cases and their share of total test time or
`uv run engtest coverage` to inspect coverage. On 0.1.1, `uv run engtest` runs the suite.
