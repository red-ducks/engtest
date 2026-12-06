"""
Run Python test functions with engtest.
"""

from collections.abc import Callable
from functools import wraps
from typing import TypeVar

__all__ = ["parameterise"]

Input = TypeVar("Input")
Expected = TypeVar("Expected")


def parameterise(
    inputs: list[Input], expected_outputs: list[Expected], description: str
) -> Callable[[Callable[[Input, Expected], None]], Callable[[], None]]:
    """
    Run a test once per input and expected output pair.
    """
    if not isinstance(inputs, list) or not isinstance(expected_outputs, list):
        raise TypeError("inputs and expected_outputs must be lists")
    if not isinstance(description, str):
        raise TypeError("description must be a string")
    if len(inputs) != len(expected_outputs):
        raise ValueError("inputs and expected_outputs must have the same length")
    if not inputs:
        raise ValueError("parameterise requires at least one case")
    if not description.strip():
        raise ValueError("description must contain non-whitespace text")

    cases = tuple(zip(inputs, expected_outputs, strict=True))

    def decorate(test: Callable[[Input, Expected], None]) -> Callable[[], None]:
        @wraps(test)
        def run() -> None:
            failures: list[Exception] = []
            for position, (value, expected) in enumerate(cases, start=1):
                try:
                    test(value, expected)
                except Exception as error:  # noqa: BLE001 - report all test failures
                    failures.append(ExceptionGroup(f"Case {position}", [error]))

            if failures:
                raise ExceptionGroup(description, failures)

        return run

    return decorate
