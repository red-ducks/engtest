import os
import sys

class Unprintable:
    def __repr__(self):
        raise ValueError("broken repr")

def test_discount():
    unavailable = Unprintable()
    total = 100
    print("test output")
    os.write(2, b"descriptor stderr\n")
    print("test stderr", file=sys.stderr)
    sys.tracebacklimit = 1
    assert True; assert total == 90
