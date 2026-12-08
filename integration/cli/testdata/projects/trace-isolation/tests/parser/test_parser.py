from engtest import data, param


@param(data.files("inputs/*.txt"))
def test_parse(path):
    """
    Read the file row and the shared format.
    """
    data.shared.path("format.txt")
    data.shared.text("format.txt")
    assert path.read_text(encoding="utf-8").strip() == "good"


@param(data.directories("cases/*"))
def test_case(case):
    """
    Read the expected value from the directory row.
    """
    assert case.text("expected.txt").strip() == "expected"


def test_other():
    """
    Read an unrelated input before failing.
    """
    data.bytes("other.txt")
    assert False
