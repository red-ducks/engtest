import textwrap

test_dedent = textwrap.dedent


def test_addition() -> None:
    assert 1 + 2 == 3
