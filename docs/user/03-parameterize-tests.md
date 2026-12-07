---
title: Run a test with several inputs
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

Run `uv run engtest test_math.py::test_add` to run all three rows. A Test ID
such as `test_math.py::test_add[0]` identifies one row. Indices count from the
top decorator, starting at zero. The Seed determines execution order.

If a row cannot bind to the function signature, engtest reports a Discovery
Error for that row and still runs valid rows. A function without `@param`
runs once with no arguments and uses the `path::function` ID.

[Read and replay failures](04-read-failures.md)
