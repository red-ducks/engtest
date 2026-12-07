from engtest import param

@param(2, 3, 4)
@param()
@param(5, 6)
def test_add(a=2, b=3, /):
    assert a + b in (5, 11)

def test_success():
    assert True
