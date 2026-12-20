---
title: Assert on printed output
---

Call `capture()` where you want recording to start. Read `stdout` and
`stderr` as often as you like. Each returns a string, including newlines.

```python
import sys

from engtest import capture


def test_server_messages():
    """
    Check startup and shutdown separately.
    """
    output = capture()
    print("Ready")
    assert output.stdout == "Ready\n"
    assert not output.stderr

    output.clear()
    print("Server stopped.", file=sys.stderr)
    assert not output.stdout
    assert output.stderr == "Server stopped.\n"
```

Each call creates an independent view. For example, a helper can call
`capture()` and clear both of its streams without changing the caller's view.
Engtest ends capture after each test or parameter row, even on failure.
Calling `capture()` outside a running test or using an expired view raises
`RuntimeError`.

**What counts?** Engtest records Python text writes to `sys.stdout` and
`sys.stderr`, including `print()`. Binary writes, raw file descriptor writes
and inherited subprocess output bypass the view. Failure diagnostics retain
the full output, including anything you cleared.
