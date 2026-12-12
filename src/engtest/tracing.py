"""
Detect existing tracers before reusing evidence or starting coverage collection.
"""

import sys
import threading


def tracing_active() -> bool:
    """
    Coverage can monitor code without a trace hook, but only once imported.
    """
    if sys.gettrace() is not None or threading.gettrace() is not None:
        return True
    if "coverage" not in sys.modules:
        return False
    from coverage import Coverage

    return Coverage.current() is not None
