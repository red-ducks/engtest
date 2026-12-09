from engtest import data, param


@param(data.files("valid/**"))
def test_parse(path):
    """
    Pass only for the nested file row.
    """
    assert path.parent.name == "sub"


@param(data.files("valid/**"))
def test_parse_again(path):
    """
    Provide a second match so the wildcard Target can start parallel workers.
    """
    assert path.name == "a[1].json"


@param(data.directories("cases/*"))
def test_case(case):
    """
    Pass only for the second directory row.
    """
    assert case.json("input.json") == 2


@param(1)
@param(2)
def test_explicit(value):
    """
    Pass only for the second numeric row.
    """
    assert value == 2
