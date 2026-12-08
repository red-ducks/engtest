def load_items():
    print("loaded")
    return [1]


def test_items():
    """
    Fail a collection assertion with a call on the left side.
    """
    assert load_items() == []
