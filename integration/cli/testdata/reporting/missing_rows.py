def test_rows():
    """
    Compare list literals with a missing row and a changed field in a later row.
    """
    assert [{"id": 1}, {"id": 3}, {"id": 4, "count": 0}] == [
        {"id": 1},
        {"id": 2},
        {"id": 3},
        {"id": 4, "count": 1},
    ]
