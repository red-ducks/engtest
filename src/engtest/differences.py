"""
Compare recovered collection operands for assertion diagnostics.
"""

import dataclasses
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Literal

from engtest.list_alignment import items_equal, unmatched_ranges

_COLLECTION_TYPES = (dict, list, set)


@dataclasses.dataclass(frozen=True)
class ValueDifference:
    path: str
    kind: Literal["changed", "missing_key", "extra_key", "missing_item", "extra_item"]
    expected: str | None = None
    actual: str | None = None


@dataclasses.dataclass(frozen=True)
class SetDifference:
    path: str
    missing: tuple[str, ...]
    extra: tuple[str, ...]
    kind: Literal["set_members"] = "set_members"


Difference = ValueDifference | SetDifference


def collection_differences(actual: object, expected: object) -> tuple[Difference, ...]:
    """
    Describe comparable built-in collections while their values are available.
    """
    actual_type = type(actual)
    if type(expected) is not actual_type or not any(actual_type is kind for kind in _COLLECTION_TYPES):
        return ()

    try:
        return tuple(_differences(actual, expected, "", set()))
    except (Exception, SystemExit):  # noqa: BLE001 - Preserve the original failure.
        return ()


def _differences(actual: object, expected: object, path: str, ancestors: set[tuple[int, int]]) -> Iterator[Difference]:
    """
    Compare compatible collections recursively while avoiding ancestor cycles.
    """
    pair = (id(actual), id(expected))
    if actual is expected or pair in ancestors:
        return

    ancestors.add(pair)
    try:
        if type(actual) is dict and type(expected) is dict:
            yield from _dict_differences(actual, expected, path, ancestors)
        elif type(actual) is list and type(expected) is list:
            yield from _list_differences(actual, expected, path, ancestors)
        elif type(actual) is set and type(expected) is set:
            yield from _set_differences(actual, expected, path)
        elif not items_equal(actual, expected):
            yield ValueDifference(path, "changed", safe_repr(expected), safe_repr(actual))
    finally:
        ancestors.remove(pair)


def _dict_differences(
    actual: Mapping[Any, object],
    expected: Mapping[Any, object],
    path: str,
    ancestors: set[tuple[int, int]],
) -> Iterator[Difference]:
    """
    Report changed, extra, and missing dictionary entries at their key paths.
    """
    for key, value in actual.items():
        key_path = f"{path}[{safe_repr(key)}]"
        if key in expected:
            yield from _differences(value, expected[key], key_path, ancestors)
        else:
            yield ValueDifference(key_path, "extra_key", actual=safe_repr(value))

    for key, value in expected.items():
        if key not in actual:
            key_path = f"{path}[{safe_repr(key)}]"
            yield ValueDifference(key_path, "missing_key", expected=safe_repr(value))


def _list_differences(
    actual: Sequence[object],
    expected: Sequence[object],
    path: str,
    ancestors: set[tuple[int, int]],
) -> Iterator[Difference]:
    """
    Pair replacements and report unpaired items in the unmatched list ranges.
    """
    for actual_indices, expected_indices in unmatched_ranges(actual, expected):
        paired = min(len(actual_indices), len(expected_indices))
        for actual_index, expected_index in zip(actual_indices, expected_indices):
            yield from _differences(
                actual[actual_index],
                expected[expected_index],
                f"{path}[{actual_index}]",
                ancestors,
            )
        for index in actual_indices[paired:]:
            yield ValueDifference(f"{path}[{index}]", "extra_item", actual=safe_repr(actual[index]))
        for index in expected_indices[paired:]:
            yield ValueDifference(f"{path}[{index}]", "missing_item", expected=safe_repr(expected[index]))


def _set_differences(actual: set[Any], expected: set[Any], path: str) -> Iterator[SetDifference]:
    """
    Report missing and extra members in a stable order.
    """
    missing = tuple(sorted(safe_repr(member) for member in expected - actual))
    extra = tuple(sorted(safe_repr(member) for member in actual - expected))
    if missing or extra:
        yield SetDifference(path, missing, extra)


def safe_repr(value: object) -> str:
    """
    Render a value for diagnostics even when its repr raises.
    """
    try:
        return repr(value)
    except (Exception, SystemExit):  # noqa: BLE001 - Diagnostics must survive broken repr.
        return f"<unavailable repr for {type(value).__name__}>"
