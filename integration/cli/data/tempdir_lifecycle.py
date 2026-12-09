import runpy
from pathlib import Path

from engtest import data, param


@param(False)
@param(True)
def test_project(fail: bool) -> None:
    """
    Use a fresh writable copy of a file alongside an empty temporary directory.
    """
    empty = data.tempdir()
    seeded = data.tempdir("nested/input.txt")
    assert empty.is_absolute()
    assert seeded.is_absolute()
    assert empty != seeded
    assert list(empty.iterdir()) == []
    assert list(seeded.iterdir()) == [seeded / "input.txt"]
    file = seeded / "input.txt"
    assert file.read_text(encoding="utf-8") == "original"
    file.write_text("changed", encoding="utf-8")
    Path(f"roots-{fail}.txt").write_text(f"{empty}\n{seeded}\n", encoding="utf-8")
    if fail:
        source = (
            'assert False, "deliberate failure after creating temporary directories"'
        )
        script = empty / "generated.py"
        script.write_text(source, encoding="utf-8")
        runpy.run_path(str(script))
