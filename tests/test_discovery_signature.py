"""
Verify which changes can affect Discovery.
"""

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
