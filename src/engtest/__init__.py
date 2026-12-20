"""
Run Python test functions with engtest.
"""

import collections.abc

from engtest._expect_error import expect_error as expect_error
from engtest._patch import patch as patch
from engtest._testdata import Case as Case
from engtest._testdata import TestDataError as TestDataError
from engtest._testdata import data as data
from engtest.capture import capture as capture

_PARAM_ROWS = "__engtest_param_rows__"
_TestFunction = collections.abc.Callable[..., object]


def param(*args: object) -> collections.abc.Callable[[_TestFunction], _TestFunction]:
    """
    Declare positional arguments for a test function.

    A single data.files or data.directories argument supplies one row per match.
    """

    def decorate(function: _TestFunction) -> _TestFunction:
        """
        Prepend this row to keep the parameter order visible in source.
        """
        # Python applies decorators from bottom to top.
        setattr(function, _PARAM_ROWS, (args, *_param_rows(function)))
        return function

    return decorate


def _param_rows(function: _TestFunction) -> tuple[tuple[object, ...], ...]:
    """
    Return the positional argument rows in decorator order.
    """
    return getattr(function, _PARAM_ROWS, ())
