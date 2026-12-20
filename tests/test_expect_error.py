import traceback
from typing import assert_type

from engtest import expect_error, param


class InvalidAge(ValueError):
    def __init__(self, value: str, minimum: int, label: str) -> None:
        """
        Record the rejected value and describe the configured minimum.
        """
        super().__init__(f"{label} must be at least {minimum}: {value}")
        self.value = value


# --- Helpers ---


def raise_error(error: BaseException) -> None:
    """
    Raise the supplied exception instance.
    """
    raise error


def _propagated_error(expected: type[Exception], original: BaseException) -> BaseException:
    """
    Observe exceptions that escape expect_error without using it to catch them.
    """
    try:
        expect_error(expected, raise_error, original)
    except (KeyError, KeyboardInterrupt, SystemExit) as error:
        return error
    raise AssertionError(f"expected {type(original).__name__} to propagate")


# --- Failures ---


def test_captures_original_exception() -> None:
    """
    Return the original exception with its exact static type and message.
    """
    invalid_age = ValueError("invalid age")

    error = expect_error(ValueError, raise_error, invalid_age)

    assert_type(error, ValueError)
    assert error is invalid_age
    assert str(error) == "invalid age"


def test_forwards_positional_and_keyword_arguments() -> None:
    """
    Forward arguments even when keywords match the helper's parameters.
    """

    def parse_age(value: str, /, *, exception_type: int, function: str) -> int:
        """
        Raise an error using the supplied positional and keyword arguments.
        """
        raise InvalidAge(value, exception_type, function)

    error = expect_error(InvalidAge, parse_age, "bad", exception_type=18, function="age")

    assert_type(error, InvalidAge)
    assert error.value == "bad"
    assert str(error) == "age must be at least 18: bad"


def test_matches_subclass() -> None:
    """
    An instance of a subclass matches the expected exception class.
    """
    invalid_age = InvalidAge("bad", 18, "age")

    error = expect_error(ValueError, raise_error, invalid_age)

    assert error is invalid_age


def test_preserves_unexpected_exception() -> None:
    """
    Keep the unexpected exception and its originating traceback.
    """
    missing_age = KeyError("age")

    propagated = _propagated_error(ValueError, missing_age)

    assert propagated is missing_age
    assert traceback.extract_tb(propagated.__traceback__)[-1].name == "raise_error"


@param(SystemExit)
@param(KeyboardInterrupt)
def test_propagates_process_control(signal_type: type[BaseException]) -> None:
    """
    Let exit and interrupt signals through even with a broad expected type.
    """
    signal = signal_type()

    propagated = _propagated_error(Exception, signal)

    assert propagated is signal
