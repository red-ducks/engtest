---
title: Use test resources
---

Request a `Test` context with a parameter annotation. Call `test.use()` to
enter a standard context manager and get its value. The return type comes
from the context manager.

```python
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

from engtest import Test


@contextmanager
def open_log(directory: Path) -> Iterator[TextIO]:
    with (directory / "events.log").open("w+", encoding="utf-8") as log:
        yield log


def test_write_log(test: Test) -> None:
    """
    A written event can be read back from the log.
    """
    directory = test.temp_dir()
    log = test.use(open_log(directory))
    log.write("started")
    log.seek(0)
    assert log.read() == "started"
```

Each call acquires its resource immediately. At case end, engtest closes
the log before removing the directory. Cleanup runs after success, a
failed assertion, or a later acquisition error. Every exit receives the
original exception if one occurred. engtest ignores suppression and
reports cleanup errors alongside any original failure.

Use one required `Test` parameter, either first positional or keyword-only.
Each [Parameter Row](03-parameterize-tests.md) gets a fresh context and
supplies only the ordinary positional arguments.

Use resources with Python's `with` statement outside engtest. For plain
test data, call an ordinary function or factory.
