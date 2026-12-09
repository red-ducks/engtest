from engtest import data, param


@param()
@param(data.files("*.txt"), "extra")
@param("first")
@param("second")
def test_value(value):
    """
    Run the two valid positional rows.
    """
    assert value in {"first", "second"}


# Selecting the same label on both names gives parallel runs two Test Cases.
test_value_again = test_value
