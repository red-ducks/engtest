"""
Capture expected exceptions from synchronous calls.
"""

from collections.abc import Callable


def expect_error(
    exception_type: type[Exception],
    function: Callable[..., object],
    /,
    *args: object,
    **kwargs: object,
) -> Exception:
    """
    Call function with the supplied arguments and return the matching exception.

    Accept subclasses of exception_type. Raise AssertionError if the call
    returns normally. Let unexpected exceptions propagate.
    """
    if not issubclass(exception_type, Exception):
        raise TypeError("expect_error requires an Exception subclass")

    try:
        function(*args, **kwargs)
    except exception_type as error:
        return error

    raise AssertionError(
        f"Expected {exception_type.__name__} to be raised, but the callable returned normally"
    )
