"""
Manage the lifetime of resources acquired by one Test Case.
"""

import contextlib
import inspect
import pathlib
import tempfile
from collections.abc import Callable
from types import TracebackType
from typing import TYPE_CHECKING


class Test:
    """
    The resource context supplied to a Test Function for one Test Case.
    """

    def __init__(self) -> None:
        self._stack = contextlib.ExitStack()
        self._cleanup_errors: list[tuple[BaseException, TracebackType | None]] = []
        self._finished = False

    if TYPE_CHECKING:
        # Reuse the standard library's generic signature on Python 3.11.
        use = contextlib.ExitStack().enter_context
    else:

        def use(self, cm: contextlib.AbstractContextManager[object]) -> object:
            """
            Enter a context manager and return its value. Release it at case end.
            """
            if self._finished:
                raise RuntimeError("This Test context has finished")

            enter = _special_method(cm, "__enter__")
            exit_resource = _special_method(cm, "__exit__")
            value = enter()

            def cleanup(
                error_type: type[BaseException] | None,
                error: BaseException | None,
                traceback: TracebackType | None,
            ) -> None:
                # Keep the exit stack's exception state unchanged for every exit.
                try:
                    exit_resource(error_type, error, traceback)
                except BaseException as cleanup_error:  # noqa: BLE001 - Finish every exit.
                    self._cleanup_errors.append(
                        (cleanup_error, cleanup_error.__traceback__)
                    )

            self._stack.push(cleanup)
            return value

    def temp_dir(self) -> pathlib.Path:
        """
        Create a temporary directory and remove it when the Test Case ends.
        """
        return pathlib.Path(self.use(tempfile.TemporaryDirectory()))

    def _finish(
        self, error: BaseException | None
    ) -> list[tuple[BaseException, TracebackType | None]]:
        self._finished = True
        if error is None:
            self._stack.close()
        else:
            self._stack.__exit__(type(error), error, error.__traceback__)
        errors, self._cleanup_errors = self._cleanup_errors, []
        return errors


def _special_method(resource: object, name: str) -> Callable[..., object]:
    # The with statement looks up special methods on the type, then binds them.
    manager_type = type(resource)
    method = inspect.getattr_static(manager_type, name, None)
    if method is None:
        raise TypeError("Test.use() requires a synchronous context manager")
    bind = getattr(type(method), "__get__", None)
    return bind(method, resource, manager_type) if bind is not None else method
