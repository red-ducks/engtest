import os
import subprocess
import sys

from engtest import capture, param


@param("first")
@param("second")
def test_row(label):
    """
    Only Python text belongs in the view, even when diagnostics contain more.
    """
    print(label, flush=True)
    output = capture()
    os.write(2, b"descriptor\n")
    subprocess.run([sys.executable, "-c", "print('child')"], check=True)
    print("before", file=sys.stderr)
    print("ready")
    assert output.stdout == "ready\n"
    assert output.stderr == "before\n"

    output.clear()
    print(label)
    print("after", file=sys.stderr)
    assert output.stdout == label + "\n"
    assert output.stderr == "after\n"
    raise ValueError("intentional failure")
