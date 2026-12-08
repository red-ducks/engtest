def load_items():
    print("loaded")
    return [1]


def test_items():
    assert load_items() == []
