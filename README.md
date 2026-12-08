# engtest

[![PyPI version](https://img.shields.io/pypi/v/engtest)](https://pypi.org/project/engtest/)
[![Python versions](https://img.shields.io/pypi/pyversions/engtest)](https://pypi.org/project/engtest/)
[![CI](https://github.com/red-ducks/engtest/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/red-ducks/engtest/actions/workflows/tests.yml?query=branch%3Amain+event%3Apush)
[![Documentation](https://img.shields.io/badge/docs-user%20guide-blue)](https://red-ducks.github.io/engtest/)
[![Built with uv](https://img.shields.io/badge/built%20with-uv-DE5FE9?logo=uv)](https://docs.astral.sh/uv/)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](https://github.com/red-ducks/engtest/blob/main/LICENSE)

Engtest runs ordinary Python test functions with plain `assert` statements.
It requires Python 3.11 or newer and has no runtime dependencies.

## Quickstart

Save this as `test_math.py`.

```python
def test_addition():
    assert 1 + 2 == 3
```

Run the test from the same directory with uv.

```sh
uvx engtest test_math.py
```

To install with pip, use `python -m pip install engtest`, then run
`engtest test_math.py`.

## Documentation

The [online documentation](https://red-ducks.github.io/engtest/) covers test
selection, parameterization, failure reports, and development setup. The guides
follow the development version. See the
[release notes](https://github.com/red-ducks/engtest/releases) for published
versions.
