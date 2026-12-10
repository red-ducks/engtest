import shutil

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
