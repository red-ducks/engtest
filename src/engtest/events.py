"""
Describe a test run independently of any reporter.
"""

import dataclasses
import traceback


@dataclasses.dataclass(frozen=True)
class SourceSpan:
    """
    One-based source lines and zero-based UTF-8 byte columns.
    """

    line: int
    column: int | None
    end_line: int
    end_column: int | None


@dataclasses.dataclass(frozen=True)
class AssertionValues:
    """
    Display values recovered from a simple equality assertion.
    """

    expected: str
    received: str


@dataclasses.dataclass(frozen=True)
class CapturedOutput:
    """
    The retained text from one Python stream during a failed Test Case.
    """

    text: str
    truncated: bool


@dataclasses.dataclass(frozen=True)
class TestResult:
    """
    The outcome of a Test Case, including elapsed seconds and failure details.
    """

    id: str
    duration: float
    failure: traceback.TracebackException | None
    values: AssertionValues | None = None
    stdout: CapturedOutput | None = None
    stderr: CapturedOutput | None = None
    expression: SourceSpan | None = None


@dataclasses.dataclass(frozen=True)
class RunStarted:
    """
    The selection and run metadata available after discovery.
    """

    test_ids: tuple[str, ...]
    seed: int
    target: str | None = None
    discovery_errors: int = 0
    workers: int = 1


@dataclasses.dataclass(frozen=True)
class RunFinished:
    """
    The wall-clock duration of discovery and test execution, in seconds.
    """

    duration: float


RunEvent = RunStarted | TestResult | RunFinished
