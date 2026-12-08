"""
Compare recovered collection operands for assertion diagnostics.
"""

import dataclasses
import difflib
from collections.abc import Iterator, Sequence
from itertools import chain
from typing import Literal, cast

_COLLECTION_TYPES = (dict, list, set)
_HASHABLE_ITEM_TYPES = (str, bytes, int, float, complex, bool, type(None))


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
    if type(expected) is not actual_type or not any(
        actual_type is kind for kind in _COLLECTION_TYPES
    ):
        return ()

    try:
        return tuple(_differences(actual, expected, "", set()))
    except (Exception, SystemExit):  # noqa: BLE001 - Preserve the original failure.
        return ()


def _differences(
    actual: object, expected: object, path: str, ancestors: set[tuple[int, int]]
) -> Iterator[Difference]:
    pair = (id(actual), id(expected))
    if actual is expected or pair in ancestors:
        return

    ancestors.add(pair)
    try:
        if type(actual) is dict and type(expected) is dict:
            yield from _dict_differences(
                cast(dict[object, object], actual),
                cast(dict[object, object], expected),
                path,
                ancestors,
            )
        elif type(actual) is list and type(expected) is list:
            yield from _list_differences(actual, expected, path, ancestors)
        elif type(actual) is set and type(expected) is set:
            missing = tuple(sorted(safe_repr(member) for member in expected - actual))
            extra = tuple(sorted(safe_repr(member) for member in actual - expected))
            if missing or extra:
                yield SetDifference(path, missing, extra)
        elif not _items_equal(actual, expected):
            yield ValueDifference(
                path, "changed", safe_repr(expected), safe_repr(actual)
            )
    finally:
        ancestors.remove(pair)


def _dict_differences(
    actual: dict[object, object],
    expected: dict[object, object],
    path: str,
    ancestors: set[tuple[int, int]],
) -> Iterator[Difference]:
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
    for actual_indices, expected_indices in _list_gaps(actual, expected):
        paired = min(len(actual_indices), len(expected_indices))
        for actual_index, expected_index in zip(actual_indices, expected_indices):
            yield from _differences(
                actual[actual_index],
                expected[expected_index],
                f"{path}[{actual_index}]",
                ancestors,
            )
        for index in actual_indices[paired:]:
            yield ValueDifference(
                f"{path}[{index}]", "extra_item", actual=safe_repr(actual[index])
            )
        for index in expected_indices[paired:]:
            yield ValueDifference(
                f"{path}[{index}]", "missing_item", expected=safe_repr(expected[index])
            )


def _list_gaps(
    actual: Sequence[object], expected: Sequence[object]
) -> Iterator[tuple[range, range]]:
    # Remove the common ends before matching, especially for long lists of duplicates.
    start = 0
    common_limit = min(len(actual), len(expected))
    while start < common_limit and _items_equal(actual[start], expected[start]):
        start += 1
    actual_stop, expected_stop = len(actual), len(expected)
    while (
        actual_stop > start
        and expected_stop > start
        and _items_equal(actual[actual_stop - 1], expected[expected_stop - 1])
    ):
        actual_stop -= 1
        expected_stop -= 1

    actual_middle = actual[start:actual_stop]
    expected_middle = expected[start:expected_stop]
    if len(actual_middle) != len(expected_middle):
        gaps = _subsequence_gaps(actual_middle, expected_middle, start)
        if gaps is not None:
            yield from gaps
            return

    # A custom item may compare equal to a hashable item while being unhashable.
    hash_items = all(
        any(type(item) is kind for kind in _HASHABLE_ITEM_TYPES)
        for item in chain(actual_middle, expected_middle)
    )
    matcher = difflib.SequenceMatcher(
        a=[_SequenceItem(item, hash_items) for item in actual_middle],
        b=[_SequenceItem(item, hash_items) for item in expected_middle],
        autojunk=False,
    )
    for (
        tag,
        actual_start,
        actual_end,
        expected_start,
        expected_end,
    ) in matcher.get_opcodes():
        if tag != "equal":
            yield (
                range(start + actual_start, start + actual_end),
                range(start + expected_start, start + expected_end),
            )


def _subsequence_gaps(
    actual: Sequence[object], expected: Sequence[object], start: int
) -> list[tuple[range, range]] | None:
    """
    Find an alignment with only insertions or only deletions, if one exists.
    """
    actual_is_longer = len(actual) > len(expected)
    shorter, longer = (expected, actual) if actual_is_longer else (actual, expected)
    gaps = []
    matched = 0
    for index, item in enumerate(longer):
        if matched < len(shorter):
            pair = (
                (item, shorter[matched])
                if actual_is_longer
                else (shorter[matched], item)
            )
            if _items_equal(*pair):
                matched += 1
                continue
        present = range(start + index, start + index + 1)
        absent = range(start + matched, start + matched)
        gaps.append((present, absent) if actual_is_longer else (absent, present))
    return gaps if matched == len(shorter) else None


class _SequenceItem:
    """
    Let SequenceMatcher align unhashable items using Python equality.
    """

    def __init__(self, value: object, hash_items: bool) -> None:
        self.value = value
        self.hash_value = hash(value) if hash_items else 0

    def __hash__(self) -> int:
        return self.hash_value

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _SequenceItem) and _items_equal(
            self.value, other.value
        )


def _items_equal(actual: object, expected: object) -> bool:
    try:
        return actual is expected or bool(actual == expected)
    except RecursionError:
        # Alignment can compare recursive items that the original assert skipped.
        return False


def safe_repr(value: object) -> str:
    try:
        return repr(value)
    except (Exception, SystemExit):  # noqa: BLE001 - Diagnostics must survive broken repr.
        return f"<unavailable repr for {type(value).__name__}>"
