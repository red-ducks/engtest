def test_long_key():
    """
    Fail on a changed value under a key longer than the CLI excerpt limit.
    """
    key = "x" * 300
    actual = {key: 1}
    expected = {key: 2}
    assert actual == expected
