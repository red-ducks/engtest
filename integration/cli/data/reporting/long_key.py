def test_long_key():
    key = "x" * 300
    actual = {key: 1}
    expected = {key: 2}
    assert actual == expected
