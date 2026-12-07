from engtest import param

def test_add():
    assert 1 + 2 == 3

@param(1, 2, 3)
@param(-2, 5, 3)
def test_add_with_inputs(a, b, expected):
    assert a + b == expected

def test_failure():
    assert False, 'deliberate failure'
