"""
Align equal list items so the structural diff only visits unmatched ranges.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterator, Sequence
from itertools import chain

_BUILTIN_SCALARS = (str, bytes, int, float, complex, bool, type(None))


def unmatched_ranges(actual: Sequence[object], expected: Sequence[object]) -> Iterator[tuple[range, range]]:
    """
    Yield paired ranges of unmatched items, using indices in the original lists.
    Equal ends are already aligned, even when the same values occur in the middle.
    """
    start, actual_stop, expected_stop = _middle_bounds(actual, expected)
    actual_middle = actual[start:actual_stop]
    expected_middle = expected[start:expected_stop]
    if len(actual_middle) != len(expected_middle):
        gaps = _subsequence_gaps(actual_middle, expected_middle, start)
        if gaps is not None:
            yield from gaps
            return

    matcher = _sequence_matcher(actual_middle, expected_middle)
    for tag, a_start, a_end, e_start, e_end in matcher.get_opcodes():
        if tag != "equal":
            yield (
                range(start + a_start, start + a_end),
                range(start + e_start, start + e_end),
            )


def _middle_bounds(actual: Sequence[object], expected: Sequence[object]) -> tuple[int, int, int]:
    """
    Trim equal prefixes and suffixes without letting them overlap.
    """
    start = 0
    common_limit = min(len(actual), len(expected))
    while start < common_limit and items_equal(actual[start], expected[start]):
        start += 1
    actual_stop, expected_stop = len(actual), len(expected)
    while (
        actual_stop > start
        and expected_stop > start
        and items_equal(actual[actual_stop - 1], expected[expected_stop - 1])
    ):
        actual_stop -= 1
        expected_stop -= 1
    return start, actual_stop, expected_stop


def _subsequence_gaps(
    actual: Sequence[object], expected: Sequence[object], start: int
) -> list[tuple[range, range]] | None:
    """
    Find an alignment with only insertions or only deletions, if one exists.
    """
    skip_actual = len(actual) > len(expected)
    gaps, actual_index, expected_index = _scan_gaps(actual, expected, start, skip_actual)

    # Every item on the shorter side must have found a match.
    if skip_actual and expected_index < len(expected):
        return None
    if not skip_actual and actual_index < len(actual):
        return None
    if actual_index < len(actual) or expected_index < len(expected):
        gaps.append(
            (
                range(start + actual_index, start + len(actual)),
                range(start + expected_index, start + len(expected)),
            )
        )
    return gaps


def _scan_gaps(
    actual: Sequence[object], expected: Sequence[object], start: int, skip_actual: bool
) -> tuple[list[tuple[range, range]], int, int]:
    """
    Skip mismatches on the longer side until one sequence is exhausted.
    """
    gaps = []
    actual_index = expected_index = 0
    while actual_index < len(actual) and expected_index < len(expected):
        if items_equal(actual[actual_index], expected[expected_index]):
            actual_index += 1
            expected_index += 1
        elif skip_actual:
            index = start + actual_index
            expected_position = start + expected_index
            gaps.append((range(index, index + 1), range(expected_position, expected_position)))
            actual_index += 1
        else:
            index = start + expected_index
            actual_position = start + actual_index
            gaps.append((range(actual_position, actual_position), range(index, index + 1)))
            expected_index += 1
    return gaps, actual_index, expected_index


def _sequence_matcher(actual: Sequence[object], expected: Sequence[object]) -> difflib.SequenceMatcher[_SequenceItem]:
    """
    Align lists with a shared hash policy that preserves cross-type equality.
    """
    # An unhashable object can compare equal to a scalar. Give both sides a
    # common hash unless all items support the built-in scalar hash contract.
    hash_items = all(any(type(item) is kind for kind in _BUILTIN_SCALARS) for item in chain(actual, expected))
    return difflib.SequenceMatcher(
        a=[_SequenceItem(item, hash_items) for item in actual],
        b=[_SequenceItem(item, hash_items) for item in expected],
        autojunk=False,
    )


class _SequenceItem:
    """
    Let SequenceMatcher align unhashable items using Python equality.
    """

    def __init__(self, value: object, hash_items: bool) -> None:
        """
        Cache a compatible hash for this value for the duration of alignment.
        """
        self.value = value
        self.hash_value = hash(value) if hash_items else 0

    def __hash__(self) -> int:
        """
        Return the hash selected for this alignment.
        """
        return self.hash_value

    def __eq__(self, other: object) -> bool:
        """
        Compare wrapped values using the same equality policy as the diff.
        """
        return isinstance(other, _SequenceItem) and items_equal(self.value, other.value)


def items_equal(actual: object, expected: object) -> bool:
    """
    Treat identity as equality and let recursive comparison fail safely.
    """
    try:
        return actual is expected or bool(actual == expected)
    except RecursionError:
        # Alignment can compare recursive items that the original assert skipped.
        return False
