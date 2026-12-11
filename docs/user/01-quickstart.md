---
title: Run your first test
---

Use **Python 3.11+** with assertions enabled. From your
[uv](https://docs.astral.sh/uv/getting-started/installation/) project root,
choose one installation.

| Version | Command |
| --- | --- |
| GitHub `main` (this guide) | `uv add --dev git+https://github.com/red-ducks/engtest.git@main` |
| [PyPI 0.1.1 guide](https://github.com/red-ducks/engtest/blob/v0.1.1/docs/user/README.md) | `uv add --dev engtest==0.1.1` |

On `main`, use `uv run engtest --version` to check the installed version.
Both builds can report `0.1.1`. Check the source in `uv.lock` to tell them apart.

Run `uv run engtest --help` for options and examples. For command-specific
help, use `uv run engtest lint -h` or `uv run engtest coverage -h`.

Working in the Engtest repository? Use [checkout setup](../dev/01-setup.md).

## Run one test

Save as `test_math.py`.

```python
def test_addition():
    """
    Check a simple sum.
    """
    assert 1 + 2 == 3
```

```sh
uv run engtest test_math.py
```

Expect one passing test. The duration varies.

```text
PASS: 1 test passed in 0.03s
```

On `main`, run `uv run engtest --all` for the full suite. On 0.1.1,
use `uv run engtest`.

[Write Engtest tests](02-features/00-write-tests.md) ·
[Select tests](02-features/01-select-tests.md) ·
[Test concepts](03-concepts/01-test-concepts.md)
