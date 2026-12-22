"""
Share command outcomes between argument parsing and test execution.
"""

import enum


class ExitCode(enum.IntEnum):
    """
    Process exit codes for a completed run.

    The CLI also uses code 2 for invalid command-line arguments.
    """

    SUCCESS = 0
    TEST_FAILURE = 1
    DISCOVERY_ERROR = 2
    NO_TESTS = 5
