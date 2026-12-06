"""
Run Python test functions with engtest.
"""

import collections.abc
import typing

_PARAM_ROWS = "__engtest_param_rows__"
_TestFunction = typing.TypeVar("_TestFunction", bound=collections.abc.Callable)


def param(*args: object) -> collections.abc.Callable[[_TestFunction], _TestFunction]:
    """
    Declare one row of positional arguments for a test function.
    """

    def decorate(function: _TestFunction) -> _TestFunction:
        # Python applies decorators from bottom to top.
        rows = getattr(function, _PARAM_ROWS, ())
        setattr(function, _PARAM_ROWS, (args, *rows))
        return function

    return decorate
