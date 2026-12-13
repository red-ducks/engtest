---
title: Patch a dependency
---

Import `patch` and select the object where your code looks up the dependency.
Engtest undoes each change when the test ends, even on failure. Helpers share
the current test's patches. Each parameter row starts fresh.

```python
import socket

from engtest import patch


def greeting():
    """
    Name the current host.
    """
    return f"Hello from {socket.gethostname()}"


def test_greeting():
    """
    Use a predictable hostname.
    """
    patch(socket).gethostname.returns("laptop")

    assert greeting() == "Hello from laptop"
```

If your code uses `from socket import gethostname`, patch `gethostname` on
the module that imported it.

## Choose a response

```python
patch(users).find.returns(None)
patch(users).find.when_called_with(1).returns("Alice")
patch(users).find.when_called_with(2).raises(ValueError("Invalid ID"))
```

The latest matching rule wins. Positional and keyword arguments must match
as supplied. Other calls use the latest default or fail if none exists.

| To… | Use |
| --- | --- |
| Raise an exception class | `patch(api).get.raises(ConnectionError)` |
| Forward arguments to a function | `patch(api).get.calls(fake_get)` |
| Supply two results and fail on a third call | `patch(api).get.returns_in_order(None, "ok")` |
| Change an existing attribute | `patch(settings).DEBUG.set(True)` |
| Set or remove a variable | `patch.env("MODE").set("dev")` or `patch.env("MODE").remove()` |
| Change one mapping entry | `patch.mapping(config).set("port", 80)` or `patch.mapping(config).remove("port")` |

Removing an absent key is safe. Patches require a running test and affect
other threads sharing the same object or environment.
