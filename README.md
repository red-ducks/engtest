# engtest

[![PyPI version](https://img.shields.io/pypi/v/engtest)](https://pypi.org/project/engtest/)
[![Python versions](https://img.shields.io/pypi/pyversions/engtest)](https://pypi.org/project/engtest/)
[![CI](https://github.com/red-ducks/engtest/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/red-ducks/engtest/actions/workflows/tests.yml?query=branch%3Amain+event%3Apush)
[![Documentation](https://img.shields.io/badge/docs-user%20guide-blue)](https://red-ducks.github.io/engtest/)
[![Built with uv](https://img.shields.io/badge/built%20with-uv-DE5FE9?logo=uv)](https://docs.astral.sh/uv/)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](https://github.com/red-ducks/engtest/blob/main/LICENSE)

## Installation

```sh
uv add engtest
```

## Documentation

Start with the [documentation](https://red-ducks.github.io/engtest/),
or go directly to the [user guide](https://red-ducks.github.io/engtest/user/quickstart.html)
or [developer guide](https://red-ducks.github.io/engtest/dev/setup.html).

When writing tests, use the [test-writing guide](https://red-ducks.github.io/engtest/user/features/write-tests.html)
to choose parameters, file inputs, and writable workspaces.

## About engtest

Engtest discovers and runs ordinary Python test functions in `test_*.py` files.
Write tests with plain `assert` statements, run them with several inputs using
`@param`, and reuse a run's seed to investigate order-dependent failures.
Engtest requires Python 3.11 or newer and uses Coverage.py to record per-test line and branch coverage in serial and parallel runs.
