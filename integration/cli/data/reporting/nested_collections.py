def test_cart():
    """
    Compare carts with changes to the total, the items, the tags, and the keys.
    """
    actual = {
        "items": ["apple", "banana", "pear"],
        "total": 12,
        "tags": {"sale", "local"},
    }
    expected = {
        "items": ["apple", "pear"],
        "total": 10,
        "tags": {"sale", "organic"},
        "currency": "GBP",
    }
    assert actual == expected, "cart differs"
