import shutil
import subprocess
import sys
from pathlib import Path

from engtest import Case, data, param
from engtest.discovery import discover


@param(data.directories("discovery/*"))
def test_discovers_sample_project(case: Case) -> None:
    """
    Discover the sample project and report its test IDs and error paths.
    """
    project = data.tempdir() / "project"
    shutil.copytree(case.directory / "project", project)

    discovery = discover(project)

    assert {
        "tests": [test.id for test in discovery.tests],
        "errors": [error.path for error in discovery.errors],
    } == case.json("expected.json"), discovery.errors


def test_unit_discovery_leaves_parsers_and_reports_unloaded() -> None:
    """
    Collect unit tests without importing the lint parser, command parser or saved reports.
    """
    root = Path(__file__).resolve().parents[1]
    probe = """\
import sys
from pathlib import Path
from engtest.discovery import discover

discovery = discover(Path.cwd(), "tests")
assert not discovery.errors, discovery.errors
assert any(test.id.startswith("tests/test_lint.py::") for test in discovery.tests)
deferred = ("libcst", "engtest._commands", "engtest.coverage_report", "engtest.times_report")
loaded = [module for module in deferred if module in sys.modules]
assert not loaded, f"Discovery imported {loaded}"
"""

    result = subprocess.run([sys.executable, "-c", probe], check=False, cwd=root, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
