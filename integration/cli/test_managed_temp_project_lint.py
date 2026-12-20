"""
Exercise the repository's temporary project rule through the installed CLI.
"""

import json
import shutil
from pathlib import Path

from engtest import data, param
from integration.cli_support import run_engtest

# --- Helpers ---


def copy_project_files(root: Path, test_paths: tuple[str, ...]) -> None:
    """
    Place the same input inside and outside the project's test paths.
    """
    fixture = Path(__file__).with_name("data") / "managed-temp-project.py.txt"
    for path in (*test_paths, "src/test_project.py", "integration/cli/helpers.py"):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fixture, target)


# --- Failures ---


@param(())
@param(("tests/test_project.py",))
def test_lint_reserves_the_obsolete_temporary_project_name_in_test_files(
    targets: tuple[str, ...],
) -> None:
    """
    Report the obsolete identifier where the project's Test Files use it.
    """
    root = data.tempdir()
    repository = Path(__file__).resolve().parents[2]
    shutil.copyfile(repository / "pyproject.toml", root / "pyproject.toml")
    shutil.copytree(repository / "lint", root / "lint", ignore=shutil.ignore_patterns("__pycache__"))
    test_paths = ("tests/test_project.py", "integration/cli/test_project.py")
    copy_project_files(root, test_paths)

    result = run_engtest(root, "lint", "--json", *targets)

    assert result.returncode == 1, result.stderr + result.stdout
    report = json.loads(result.stdout)
    assert report["errors"] == []
    findings = report["violations"]
    assert len(findings) == 3 * len(targets or test_paths)
    assert {(item["path"], item["function"]) for item in findings} == {
        (path, function)
        for path in targets or test_paths
        for function in ("test_direct", "test_qualified", "test_renamed_import")
    }
    assert {item["rule_name"] for item in findings} == {"managed_tempdir"}
    assert all("data.tempdir()" in item["message"] for item in findings)
