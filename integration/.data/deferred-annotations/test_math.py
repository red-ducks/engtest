from typing import TYPE_CHECKING

from engtest import param

if TYPE_CHECKING:
    from decimal import Decimal

@param(42)
def test_value(value: Decimal):
    assert value == 42
