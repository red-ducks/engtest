import unittest

from engtest import parameterise


class ParameteriseTests(unittest.TestCase):
    def test_runs_each_pair_in_order(self) -> None:
        seen: list[tuple[object, object]] = []

        @parameterise([None, (1, 2)], [False, {"valid": True}], "pairs in order")
        def record(value: object, expected: object) -> None:
            seen.append((value, expected))

        record()

        self.assertEqual(seen, [(None, False), ((1, 2), {"valid": True})])

    def test_rejects_invalid_declarations(self) -> None:
        invalid_declarations = [
            ([1, 2], [1], "has the same lengths", "same length"),
            ([], [], "has cases", "at least one case"),
            ([1], [1], " \t", "description"),
        ]
        for inputs, expected, description, message in invalid_declarations:
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(ValueError, message),
            ):
                parameterise(inputs, expected, description)

    def test_reports_each_failure_after_running_all_cases(self) -> None:
        seen: list[int] = []

        @parameterise([2, 3, 4], [5, 9, 17], "squares integers")
        def check_square(value: int, expected: int) -> None:
            seen.append(value)
            self.assertEqual(value**2, expected)

        with self.assertRaisesRegex(ExceptionGroup, "squares integers") as failure:
            check_square()

        self.assertEqual(seen, [2, 3, 4])
        self.assertEqual(
            [str(case) for case in failure.exception.exceptions],
            ["Case 1 (1 sub-exception)", "Case 3 (1 sub-exception)"],
        )
        self.assertIsNotNone(failure.exception.subgroup(AssertionError))

    def test_reports_positions_separately_when_cases_raise_the_same_error(self) -> None:
        error = ValueError("shared error")

        @parameterise([1, 2], [1, 2], "repeated error")
        def check(value: int, expected: int) -> None:
            raise error

        with self.assertRaises(ExceptionGroup) as failure:
            check()

        first, second = failure.exception.exceptions
        assert isinstance(first, ExceptionGroup)
        assert isinstance(second, ExceptionGroup)
        self.assertEqual((first.message, second.message), ("Case 1", "Case 2"))
        self.assertEqual(first.exceptions, (error,))
        self.assertEqual(second.exceptions, (error,))
        self.assertFalse(hasattr(error, "__notes__"))
