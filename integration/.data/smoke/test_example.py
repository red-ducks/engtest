from pathlib import Path

def test_passing():
    Path("ran").touch()

def test_failing():
    assert False, "deliberate smoke failure"
