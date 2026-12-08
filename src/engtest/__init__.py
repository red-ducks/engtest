"""
Run Python test functions with engtest.
"""

import collections.abc

from engtest._testdata import TestDataError as TestDataError
from engtest._testdata import data as data

_PARAM_ROWS = "__engtest_param_rows__"
_TestFunction = collections.abc.Callable[..., object]


def param(*args: object) -> collections.abc.Callable[[_TestFunction], _TestFunction]:
    """
    Declare one row of positional arguments for a test function.
    """

    def decorate(function: _TestFunction) -> _TestFunction:
        # Python applies decorators from bottom to top.
        setattr(function, _PARAM_ROWS, (args, *_param_rows(function)))
        return function

    return decorate


def _param_rows(function: _TestFunction) -> tuple[tuple[object, ...], ...]:
    """
    Return the positional argument rows in decorator order.
    """
    return getattr(function, _PARAM_ROWS, ())
