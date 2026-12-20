import builtins
import os
from contextvars import Context, copy_context
from types import SimpleNamespace

from engtest import expect_error, param, patch
from engtest.discovery import TestCase
from engtest.execution import run_tests

# --- Helpers ---


def _change_timeout(settings: SimpleNamespace) -> None:
    """
    Override the same setting twice and fail with its final value.
    """
    patch(settings).timeout.set(10)
    patch(settings).timeout.set(5)
    raise ValueError(settings.timeout)


class Settings:
    timeout = 30


def _update_mapping(values: dict[int, str | None]) -> None:
    """
    Exercise removal, insertion and replacement in a helper.
    """
    entries = patch.mapping(values)
    entries.remove(1)
    entries.remove(1)
    entries.set(2, "new")
    entries.set(3, None)
    assert values == {2: "new", 3: None}
    values[4] = "keep"


def _update_environment(name: str) -> None:
    """
    Remove a variable twice and provide a replacement.
    """
    patch.env(name).remove()
    patch.env(name).remove()
    assert name not in os.environ
    patch.env(name).set("inner")
    assert os.environ[name] == "inner"


class Directory:
    def find(self, key: int) -> str:
        """
        Provide an inherited method for each row.
        """
        return str(key)


def _clear_override(directory: Directory) -> None:
    """
    Delete the instance override before normal cleanup.
    """
    patch(directory).find.returns("Alice")
    delattr(directory, "find")


# --- Tests ---


def test_inherited_attribute_is_unshadowed() -> None:
    """
    Restore inheritance without leaving a copy of the previous value.
    """
    settings = Settings()
    case = TestCase("settings", lambda: patch(settings).timeout.set(5))

    (result,) = run_tests([case], seed=None).tests

    assert result.failure is None
    assert "timeout" not in vars(settings)


def test_mapping_changes_only_selected_keys() -> None:
    """
    Restore missing and existing keys while retaining unrelated writes.
    """
    values = {1: None, 2: "old"}

    (result,) = run_tests([TestCase("mapping", lambda: _update_mapping(values))], seed=None).tests

    assert result.failure is None
    assert values == {1: None, 2: "old", 4: "keep"}


def test_environment_is_restored() -> None:
    """
    Restore an outer value after an inner Test Case changes it.
    """
    name = "ENGTEST_PATCH_SAMPLE"
    patch.env(name).set("outer")

    (result,) = run_tests([TestCase("env", lambda: _update_environment(name))], seed=None).tests

    assert result.failure is None
    assert os.environ[name] == "outer"


def test_method_replacement() -> None:
    """
    A later replacement forwards arguments without adding a receiver.
    """
    api = SimpleNamespace(find=str)
    patch(api).find.returns("fixed")
    first = api.find(42)
    patch(api).find.calls(round)

    assert first == "fixed"
    assert api.find(2.345, ndigits=1) == 2.3


@param("Alice")
@param("Bob")
def test_instance_rules_are_local_to_the_row(name: str) -> None:
    """
    A fresh instance patch can override the class without inheriting its rules.
    """
    directory = Directory()
    original = directory.find(1)
    patch(Directory).find.when_called_with(1).returns("shared")
    patch(directory).find.returns(name)

    assert original == "1"
    assert Directory().find(1) == "shared"
    assert directory.find(1) == name


def test_inherited_override_already_deleted() -> None:
    """
    Deleting the temporary override early leaves nothing to remove.
    """
    directory = Directory()

    (result,) = run_tests([TestCase("clear", lambda: _clear_override(directory))], seed=None).tests

    assert result.failure is None
    assert directory.find(1) == "1"


def test_restore_patched_setattr() -> None:
    """
    Cleanup uses the original setter even when the test replaces it.
    """
    original = builtins.setattr
    case = TestCase("setter", lambda: patch(builtins).setattr.returns(None))

    (result,) = run_tests([case], seed=None).tests

    restored = builtins.setattr
    builtins.setattr = original
    assert result.failure is None
    assert restored is original


# --- Failures ---


def test_restore_repeated_attribute_after_failure() -> None:
    """
    Unwind helper changes in reverse order even when the Test Case fails.
    """
    settings = SimpleNamespace(timeout=30)

    (result,) = run_tests([TestCase("timeout", lambda: _change_timeout(settings))], seed=None).tests

    assert result.failure is not None
    assert "ValueError: 5" in result.failure.traceback
    assert settings.timeout == 30


def test_missing_attribute_suggests_spelling() -> None:
    """
    Reject a misspelt setting as soon as it is selected.
    """
    settings = SimpleNamespace(DEBUG=False)

    error = expect_error(AttributeError, getattr, patch(settings), "DEBIG")

    assert "DEBIG" in str(error)
    assert "DEBUG" in str(error)


def test_raise_class_and_instance() -> None:
    """
    Raise a fresh exception from a class or the supplied instance.
    """
    api = SimpleNamespace(get=str)
    patch(api).get.raises(ConnectionError)
    first = expect_error(ConnectionError, api.get, 1)
    failure = ValueError("invalid key")
    patch(api).get.raises(failure)

    assert first.args == ()
    assert expect_error(ValueError, api.get, 2) is failure


def test_sequence_exhaustion() -> None:
    """
    Report the target and count instead of repeating the final result.
    """
    api = SimpleNamespace(get=str)
    patch(api).get.returns_in_order(None, "ok")
    results = [api.get(), api.get()]

    error = expect_error(AssertionError, api.get)

    assert results == [None, "ok"]
    assert "get" in str(error)
    assert "2" in str(error)


def test_matching_calls() -> None:
    """
    Match positional and keyword arguments, leaving the default for other calls.
    """
    api = SimpleNamespace(find=str)
    patch(api).find.returns(None)
    patch(api).find.when_called_with([1], active=True).returns("old")
    patch(api).find.when_called_with([1], active=True).returns("Alice")
    patch(api).find.when_called_with(2).raises(KeyError)

    assert api.find([1], active=True) == "Alice"
    assert api.find([1], active=False) is None
    assert api.find(3) is None
    assert isinstance(expect_error(KeyError, api.find, 2), KeyError)


def test_unmatched_call_fails_without_a_default() -> None:
    """
    Identify the unexpected input without falling through to the original.
    """
    api = SimpleNamespace(find=str)
    patch(api).find.when_called_with(1).returns("Alice")

    error = expect_error(AssertionError, api.find, 42, active=True)

    assert "find" in str(error)
    assert "42" in str(error)
    assert "active" in str(error)


def test_patch_requires_a_running_case() -> None:
    """
    An empty or expired execution context cannot install patches.
    """
    contexts = [Context()]
    case = TestCase("save", lambda: contexts.append(copy_context()))

    (result,) = run_tests([case], seed=None).tests

    assert result.failure is None
    assert len(contexts) == 2
    empty, expired = contexts
    assert "Test Case" in str(expect_error(RuntimeError, empty.run, patch, os))
    assert "Test Case" in str(expect_error(RuntimeError, expired.run, patch, os))


def test_private_target_attribute() -> None:
    """
    A dependency may have an attribute named _target.
    """
    settings = SimpleNamespace(_target="old")
    patch(settings)._target.set("new")

    assert settings._target == "new"
    assert "_target" in str(expect_error(AttributeError, getattr, patch(object()), "_target"))
