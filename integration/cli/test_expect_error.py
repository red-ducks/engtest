import json
import shutil
from pathlib import Path

from engtest import cli, data
from integration.cli_support import ENGTEST

FIXTURE = Path(__file__).parent / "data" / "expect_error.py.txt"


# --- Failures ---


def test_reports_expected_error_when_call_returns() -> None:
    """
    A normal return reports the missing exception and the test call site.
    """
    root = data.tempdir()
    shutil.copyfile(FIXTURE, root / "test_age.py")

    result = cli.run(ENGTEST, "test_age.py::test_normal_return", cwd=root)

    assert result.exit_code == 1, result.stderr + result.stdout
    assert (
        "Exception: AssertionError: Expected ValueError to be raised, but the callable returned normally"
    ) in result.stdout
    assert "Called from: test_age.py:14" in result.stdout


def test_reports_unexpected_exception_at_its_origin() -> None:
    """
    A different exception keeps its source location and traceback.
    """
    root = data.tempdir()
    shutil.copyfile(FIXTURE, root / "test_age.py")

    result = cli.run(ENGTEST, "test_age.py::test_wrong_type", cwd=root)

    assert result.exit_code == 1, result.stderr + result.stdout
    assert "Exception: KeyError: 'age'" in result.stdout
    assert "Location: test_age.py:6" in result.stdout
    assert "Called from: test_age.py:21" in result.stdout
    trace_path = root / result.stdout.splitlines()[-1].removeprefix("  Trace: ")
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    assert 'raise KeyError("age")' in trace["traceback"]
