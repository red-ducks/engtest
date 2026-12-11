---
title: Run a test with several inputs
aliases:
  - ../parameterize-tests.html
---

Stack one `@param` per set of positional arguments. Each row gets its own
result. Save this as `test_math.py`.

```python
from engtest import param


@param(1, 2, 3)
@param(2, 3, 5)
@param(0, 0, 0)
def test_add(a: int, b: int, expected: int):
    """
    Check each sum.
    """
    assert a + b == expected
```

| Command | Rows |
| --- | --- |
| `uv run engtest test_math.py::test_add` | All three |
| `uv run engtest 'test_math.py::test_add[0]'` | Only `(1, 2, 3)` |

Explicit rows use the decorator's position, starting at zero from the top.
Shuffling preserves IDs. [File and directory rows](04-load-test-data.md)
use path labels.

A duplicate label or arguments that don't fit the signature cause a discovery
error. Other valid rows still run. Without `@param`, Engtest calls the
function once with no arguments and gives it no row label.

[Read and replay failures](05-read-failures.md)
