"""
Verify which changes can affect Discovery.
"""

from engtest import param
from engtest.discovery_signature import discovery_signature, matches_discovery


def test_discovery_signature_keeps_import_time_execution() -> None:
    """
    A runtime-only body is replaceable, but a body used at import time is guarded.
    """
    original = b"def value():\n    return 1\n"
    changed = b"def value():\n    return 42\n"

    cold = discovery_signature(original, {1}, test_file=False)
    warm = discovery_signature(original, {1, 2}, test_file=False)
    lazy = discovery_signature(original, None, test_file=False)

    assert matches_discovery(changed, cold)
    assert matches_discovery(changed, lazy)
    assert not matches_discovery(changed, warm)
    assert not matches_discovery(changed + b"VALUE = value()\n", cold)


@param(b"@decorate\ndef value():\n    return 1\n")
@param(b"def value():\n    return 0\nasync def value():\n    return 1\n")
def test_discovery_signature_guards_nonreplaceable_bodies(source: bytes) -> None:
    """
    Guard decorated bodies and names with multiple definitions.
    """
    signature = discovery_signature(source, set(), test_file=False)
    changed = source.replace(b"return 1", b"return 42")

    assert matches_discovery(source, signature)
    assert not matches_discovery(changed, signature)


def test_discovery_signature_ignores_new_plain_tests() -> None:
    """
    A newly added plain Test Function does not change the saved signature.
    """
    source = b"def test_original():\n    pass\n"
    signature = discovery_signature(source, {1}, test_file=True)

    assert matches_discovery(source + b"def test_new():\n    pass\n", signature)
