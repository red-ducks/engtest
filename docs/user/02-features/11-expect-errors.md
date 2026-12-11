---
title: Test for an exception
---

Pass the exception class, the callable and its arguments to `expect_error`.
Pass `int` itself so the helper calls it with `"bad"` and catches the error.

```python
from engtest import expect_error


def test_rejects_invalid_age() -> None:
    """
    Check that the error identifies the invalid value.
    """
    error = expect_error(ValueError, int, "bad")

    assert "bad" in str(error)
```

| The callable… | Result |
| --- | --- |
| Raises the expected type or a subclass | Returns the original exception, typed as the requested class |
| Returns normally | Raises `AssertionError` at the check |
| Raises anything else | Propagates with its traceback, including `KeyboardInterrupt` and `SystemExit` |

The first two arguments are positional. Use an `Exception` subclass and a
synchronous callable that raises during the call. Engtest forwards all
remaining positional and keyword arguments to it.
