class EqualToOne:
    def __eq__(self, other):
        return other == 1


def test_items():
    """
    Compare lists where an unhashable item equals 1 across other edits.
    """
    actual = [EqualToOne(), "old", "end"]
    expected = ["inserted", 1, "new", "end"]
    assert actual == expected
