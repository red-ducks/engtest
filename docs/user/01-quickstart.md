---
title: Run your first test
---

Use Python 3.11 or newer. These guides follow engtest's development version.
With access to the GitHub repository, run this from your uv project's root.

```sh
uv add --dev 'engtest @ git+https://github.com/red-ducks/engtest.git@main'
```

In an engtest checkout, run `uv sync --locked`. The PyPI release, available
with `uv add --dev engtest`, has different selection and reporting behavior.

Save this as `test_math.py`.

```python
def test_addition():
    assert 1 + 2 == 3
```

Run it with `uv run engtest test_math.py`. A passing run prints one line.

```text
PASS: 1 test passed in 0.00s
```

Test functions must be defined in the test file, start with `test_`, and be
synchronous and non-generator functions. Run Python with assertions enabled.

[Select tests](02-select-tests.md) · [Glossary](../GLOSSARY.md)
