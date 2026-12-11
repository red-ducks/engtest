from collections.abc import Callable
from typing import ParamSpec, TypeVar

_ExpectedError = TypeVar("_ExpectedError", bound=Exception)
_CallParameters = ParamSpec("_CallParameters")

def expect_error(
    exception_type: type[_ExpectedError],
    function: Callable[_CallParameters, object],
    /,
    *args: _CallParameters.args,
    **kwargs: _CallParameters.kwargs,
) -> _ExpectedError: ...
