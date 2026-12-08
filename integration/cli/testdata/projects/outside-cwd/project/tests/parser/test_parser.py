from helper import local_message

from engtest import data, param

MODULE_DATA = data.text("message")


@param(data.files("inputs/*.txt"))
def test_parse(path):
    """
    Resolve scope from the Test File during import and execution.
    """
    assert MODULE_DATA == local_message() == "local"
    assert data.shared.text("message") == "shared"
    assert path.is_absolute()
    assert path.read_text(encoding="utf-8") == path.stem
