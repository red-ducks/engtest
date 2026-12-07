"""
Read exception information across supported Python versions.
"""

import traceback


def exception_type(snapshot: traceback.TracebackException) -> str:
    """
    Return the exception type across supported traceback module versions.
    """
    name = getattr(snapshot, "exc_type_str", None)
    if name:
        return name
    return (
        snapshot.exc_type.__qualname__ if snapshot.exc_type is not None else "Exception"
    )
