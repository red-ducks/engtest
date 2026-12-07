from engtest import param

@param(1, 2, 4)
@param(2, 3, 5)
@param(0, 0, 0)
def test_add(a: int, b: int, expected: int):
    assert a + b == expected

def test_success():
    assert True
