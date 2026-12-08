def test_rows():
    assert [{"id": 1}, {"id": 3}, {"id": 4, "count": 0}] == [
        {"id": 1},
        {"id": 2},
        {"id": 3},
        {"id": 4, "count": 1},
    ]
