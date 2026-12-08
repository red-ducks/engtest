class EqualToOne:
    def __eq__(self, other):
        return other == 1


def test_items():
    actual = [EqualToOne(), "old", "end"]
    expected = ["inserted", 1, "new", "end"]
    assert actual == expected
