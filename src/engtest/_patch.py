"""
Replace dependencies for the duration of one Test Case.
"""

import difflib
import inspect
import os
from builtins import setattr as _setattr
from collections.abc import Callable, Generator, MutableMapping
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any


@dataclass
class _Scope:
    cleanup: ExitStack
    replacements: dict[tuple[int, str], "_Replacement"] = field(default_factory=dict)
    active: bool = True


_current: ContextVar[_Scope | None] = ContextVar("engtest_patches", default=None)


@contextmanager
def patch_context() -> Generator[None]:
    """
    Restore changes in reverse order on every exit from a Test Case.
    """
    with ExitStack() as cleanup:
        scope = _Scope(cleanup)
        token = _current.set(scope)
        try:
            yield
        finally:
            scope.active = False
            _current.reset(token)


def _scope() -> _Scope:
    """
    Require a running Test Case for every change.
    """
    scope = _current.get()
    if scope is None or not scope.active:
        raise RuntimeError("patch requires an executing Engtest Test Case")
    return scope


_Arguments = tuple[tuple[object, ...], dict[str, object]]
_Function = Callable[..., object]


@dataclass
class _Replacement:
    name: str
    default: _Function | None = None
    rules: list[tuple[_Arguments, _Function]] = field(default_factory=list)

    def __call__(self, /, *args: object, **kwargs: object) -> object:
        """
        Prefer the newest matching rule, including for unhashable inputs.
        """
        for expected, function in reversed(self.rules):
            if expected == (args, kwargs):
                return function(*args, **kwargs)
        if self.default is None:
            raise AssertionError(f"No patch matched {self.name} with args={args!r}, kwargs={kwargs!r}")
        return self.default(*args, **kwargs)


@dataclass
class _Behaviour:
    target: object
    name: str
    match: _Arguments | None = None

    def raises(self, error: type[BaseException] | BaseException) -> None:
        """
        Raise the supplied exception class or instance on each call.
        """

        def fail(*args: object, **kwargs: object) -> None:
            """
            Let Python instantiate an exception class for each call.
            """
            raise error

        self.calls(fail)

    def returns_in_order(self, *values: object) -> None:
        """
        Supply one result per call and reject extra calls.
        """
        remaining = iter(values)

        def take_next(*args: object, **kwargs: object) -> object:
            """
            Identify the exhausted sequence in the failure.
            """
            try:
                return next(remaining)
            except StopIteration:
                raise AssertionError(f"{self.name} exhausted all {len(values)} configured results") from None

        self.calls(take_next)

    def returns(self, value: object) -> None:
        """
        Return the same value on every call.
        """
        self.calls(lambda *args, **kwargs: value)

    def calls(self, function: Callable[..., object]) -> None:
        """
        Forward the call to a replacement.
        """
        current = getattr(self.target, self.name)
        if not callable(current) or not callable(function):
            raise TypeError(f"Patching {self.name!r} requires a callable target and replacement")
        replacements = _scope().replacements
        key = (id(self.target), self.name)
        replacement = replacements.get(key)
        if replacement is None or replacement is not current:
            replacement = _Replacement(self.name)
            _Attribute(self.target, self.name).set(replacement)
            replacements[key] = replacement
        if self.match is None:
            replacement.default = function
        else:
            replacement.rules.append((self.match, function))


def _remove_override(target: object, name: str) -> None:
    """
    Unshadow an inherited attribute if the override still exists.
    """
    if name in vars(target):
        delattr(target, name)


class _Attribute(_Behaviour):
    def when_called_with(self, /, *args: object, **kwargs: object) -> _Behaviour:
        """
        Restrict the next behaviour to exactly these arguments.
        """
        return _Behaviour(self.target, self.name, (args, kwargs))

    def set(self, value: object) -> None:
        """
        Replace an existing attribute until the Test Case ends.
        """
        cleanup = _scope().cleanup
        local = getattr(self.target, "__dict__", {})
        descriptor = inspect.getattr_static(type(self.target), self.name, None)
        if self.name not in local and not inspect.isdatadescriptor(descriptor):
            _setattr(self.target, self.name, value)
            cleanup.callback(_remove_override, self.target, self.name)
            return
        original = local[self.name] if self.name in local else getattr(self.target, self.name)
        _setattr(self.target, self.name, value)
        cleanup.callback(_setattr, self.target, self.name, original)


@dataclass
class _Target:
    __target: object

    def __getattr__(self, name: str) -> _Attribute:
        """
        Select an attribute by name.
        """
        try:
            inspect.getattr_static(self.__target, name)
        except AttributeError:
            matches = difflib.get_close_matches(name, dir(self.__target), n=1)
            hint = f" Did you mean {matches[0]!r}?" if matches else ""
            raise AttributeError(f"Cannot patch missing attribute {name!r}.{hint}") from None
        return _Attribute(self.__target, name)


@dataclass
class _Mapping:
    entries: MutableMapping[Any, Any]

    def _remember(self, key: object) -> None:
        """
        Save just this key, including absence.
        """
        cleanup = _scope().cleanup
        if key in self.entries:
            cleanup.callback(self.entries.__setitem__, key, self.entries[key])
            return
        cleanup.callback(self.entries.pop, key, None)

    def set(self, key: object, value: object) -> None:
        """
        Add or replace one entry.
        """
        self._remember(key)
        self.entries[key] = value

    def remove(self, key: object) -> None:
        """
        Ensure an entry is absent.
        """
        self._remember(key)
        self.entries.pop(key, None)


@dataclass
class _Environment:
    name: str

    def set(self, value: str) -> None:
        """
        Set an environment variable.
        """
        _Mapping(os.environ).set(self.name, value)

    def remove(self) -> None:
        """
        Ensure the variable is absent.
        """
        _Mapping(os.environ).remove(self.name)


class _Patch:
    def env(self, name: str) -> _Environment:
        """
        Select an environment variable.
        """
        _scope()
        return _Environment(name)

    def mapping(self, entries: MutableMapping[Any, Any]) -> _Mapping:
        """
        Select a mutable mapping.
        """
        _scope()
        return _Mapping(entries)

    def __call__(self, target: object) -> _Target:
        """
        Select the object where the code looks up a dependency.
        """
        _scope()
        return _Target(target)


patch = _Patch()
