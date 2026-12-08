import os
import sys

print("import output")
saved_stdout = sys.stdout


def test_pass():
    """
    Write to stdout, stderr, and a raw file descriptor.
    """
    print("test output", file=saved_stdout, flush=True)
    print("test stderr", file=sys.stderr)
    os.write(1, b"descriptor output\n")
