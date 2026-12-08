---
title: Run a test with several inputs
aliases:
  - ../parameterize-tests.html
---

Add one `@param(...)` decorator for each set of positional arguments.
For example, save this in `test_math.py`.

```python
from engtest import param


@param(1, 2, 3)
@param(2, 3, 5)
@param(0, 0, 0)
def test_add(a: int, b: int, expected: int):
    assert a + b == expected
```

Run `uv run engtest test_math.py::test_add` to run all three rows. Run
`uv run engtest 'test_math.py::test_add[0]'` to select the first row.

Test IDs number rows from top to bottom, starting at zero. Here,
`test_math.py::test_add[0]` always identifies `@param(1, 2, 3)`, the top
decorator. Changing the Seed can change execution order while the IDs stay
the same.

If a row cannot bind to the function signature, engtest reports a Discovery
Error for that row and still runs valid rows. A function without `@param`
runs once and uses the `path::function` ID. A parameter annotated as `Test`
receives a context separately from the positional arguments in each row.

[Generate rows from files or directories](04-load-test-data.md)

[Use test resources](08-use-test-resources.md)

[Read and replay failures](05-read-failures.md)
