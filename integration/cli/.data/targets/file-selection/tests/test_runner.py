def test_success():
    assert True

def test_failure():
    assert False, 'deliberate failure'

def test_exception():
    raise RuntimeError('unexpected')

class TestExample:
    def test_method(self):
        assert False
