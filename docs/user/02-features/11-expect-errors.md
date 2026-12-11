---
title: Test for an exception
---

Pass an `Exception` subclass and a synchronous callable to `expect_error`,
then inspect the returned exception with ordinary asserts.

```python
from engtest import expect_error


def parse_age(value: str) -> int:
    if not value.isdecimal():
        raise ValueError("invalid age")
    return int(value)


def test_rejects_invalid_age() -> None:
    """
    Check the message for an invalid age.
    """
    error = expect_error(ValueError, parse_age, "bad")

    assert str(error) == "invalid age"
```

The first two arguments are positional. Any remaining positional or keyword
arguments go to the callable. The helper returns the original exception
instance, including instances of subclasses. Its static return type is the
exception class you pass.

If the callable returns normally, Engtest reports an `AssertionError` and
shows the test call site. The helper lets unexpected exceptions, including
`KeyboardInterrupt` and `SystemExit`, propagate with their original traceback.
Use a callable that raises during the call.
