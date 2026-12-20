"""
Exercise lint discovery and reporting through the CLI.
"""

import json
import shutil
from pathlib import Path

from engtest import data, param
from integration.cli_support import invoke_cli, run_engtest

DISCOVERY_PROJECT = Path(__file__).parent / "data" / "lint-discovery" / "project"


# --- Helpers ---


def discovery_project(configured: bool = True) -> Path:
    """
    Copy the lint discovery fixture into a temporary project.
    """
    root = data.tempdir()
    shutil.copytree(DISCOVERY_PROJECT, root, dirs_exist_ok=True)
    (root / "lint/rules.py.txt").rename(root / "lint/rules.py")
    if not configured:
        (root / "pyproject.toml").unlink()
    return root


def _install_rule_layout(root: Path, layout: str) -> None:
    """
    Set up a project with absent, empty, or broken default rules.
    """
    rule_file = root / "lint/rules.py"
    if layout == "missing":
        rule_file.rename(rule_file.with_name("not_rules.py"))
        return
    shutil.copyfile(DISCOVERY_PROJECT.parent / layout, rule_file)


# --- Tests ---


def test_lint_accepts_explicit_target() -> None:
    """
    Restrict checking to the requested file and emit parseable JSON.
    """
    root = data.tempdir("projects/lint")

    result = run_engtest(root, "lint", "--json", "src/passing.py")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"errors": [], "violations": []}


def test_lint_skips_when_no_rules_are_enabled() -> None:
    """
    Skip checking when defaults are off and discovery finds no project rules.
    """
    root = discovery_project()
    _install_rule_layout(root, "missing")

    result = run_engtest(root, "lint")

    assert result.returncode == 0, result.stderr + result.stdout
    assert "no lint rules enabled" in result.stdout


# --- Failures ---


@param(True, [], ["a_one_line", "z_allowed_name"])
@param(False, ["src/subject.py"], ["function_docstring", "a_one_line", "z_allowed_name"])
def test_lint_discovers_project_rules_when_list_is_omitted(
    configured: bool, targets: list[str], expected: list[str]
) -> None:
    """
    Run all locally defined rules with configured paths or a CLI target.
    """
    root = discovery_project(configured)

    result = run_engtest(root, "lint", "--json", *targets)

    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["errors"] == []
    assert [(item["path"], item["rule_name"]) for item in report["violations"]] == [
        ("src/subject.py", name) for name in expected
    ]


def test_lint_explicit_rules_select_and_order_rules_for_a_target() -> None:
    """
    Apply the configured selection in order to a CLI target outside paths.
    """
    root = discovery_project()
    shutil.copyfile(root / "src/subject.py", root / "outside.py")
    with (root / "pyproject.toml").open("a", encoding="utf-8") as config:
        config.write('rules = ["lint.rules:z_allowed_name", "lint.helpers:from_elsewhere", "lint.rules:alias"]\n')

    result = run_engtest(root, "lint", "--json", "outside.py")

    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["errors"] == []
    assert [(item["path"], item["rule_name"]) for item in report["violations"]] == [
        ("outside.py", "z_allowed_name"),
        ("outside.py", "from_elsewhere"),
        ("outside.py", "z_allowed_name"),
    ]


def test_lint_explicit_empty_rules_are_invalid() -> None:
    """
    Reject an empty list even when the project has discoverable rules.
    """
    root = discovery_project()
    with (root / "pyproject.toml").open("a", encoding="utf-8") as config:
        config.write("rules = []\n")

    result = invoke_cli(root, "lint")

    assert result.returncode == 2, result.stderr + result.stdout
    assert "configure at least one rule in tool.engtest.lint.rules" in result.stderr


@param("missing")
@param("no_rules.py.txt")
def test_lint_without_project_rules(layout: str) -> None:
    """
    Run the bundled checks alone when discovery finds nothing.
    """
    root = discovery_project()
    _install_rule_layout(root, layout)
    (root / "pyproject.toml").unlink()

    result = run_engtest(root, "lint", "--json", "src/subject.py")

    assert result.returncode == 1, result.stderr + result.stdout
    report = json.loads(result.stdout)
    assert report["errors"] == []
    assert [item["rule_name"] for item in report["violations"]] == ["function_docstring"]


def test_lint_reports_broken_project_rules() -> None:
    """
    Report broken rule imports even when defaults are disabled.
    """
    root = discovery_project()
    _install_rule_layout(root, "broken_rules.py.txt")

    result = run_engtest(root, "lint", "--json")

    assert result.returncode == 2, result.stderr
    report = json.loads(result.stdout)
    assert report["violations"] == []
    assert len(report["errors"]) == 1
    assert "lint/rules.py: RuntimeError: rule import failed" in report["errors"][0]


def test_lint_rejects_split_if_headers() -> None:
    """
    Report the keyword for split headers and allow multiline bodies.
    """
    root = data.tempdir()
    test_dir = Path(__file__).resolve().parent
    fixture = test_dir / "data/if-headers/subject.py.txt"
    repo = test_dir.parents[1]
    shutil.copyfile(repo / "pyproject.toml", root / "pyproject.toml")
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "integration/cli/data").mkdir(parents=True)
    shutil.copytree(repo / "lint", root / "lint", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(fixture, root / "src/subject.py")
    shutil.copyfile(fixture, root / "integration/cli/data/excluded.py")

    result = run_engtest(root, "lint", "--json")

    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["errors"] == []
    assert {entry["path"] for entry in report["violations"]} == {"src/subject.py"}
    findings = [(entry["rule_name"], entry["line"], entry["column"]) for entry in report["violations"]]
    assert findings == [
        ("single_line_if_header", 1, 1),
        ("single_line_if_header", 9, 1),
        ("single_line_if_header", 18, 9),
    ]


def test_lint_reports_all_source_violations() -> None:
    """
    Report both violating files without importing them or walking exclusions.
    """
    root = data.tempdir("projects/lint")

    result = run_engtest(root, "lint")

    assert result.returncode == 1, result.stderr
    assert "one_line src/second.py:1:1" in result.stdout
    assert "one_line src/subject.py:4:1" in result.stdout
    assert "assert length == 1" in result.stdout
    assert "Expected: 1" in result.stdout
    assert "Actual: 2" in result.stdout
    assert "ignored" not in result.stdout
    assert not result.stderr


def test_lint_reports_errors_alongside_violations() -> None:
    """
    Report source and rule errors while retaining all other findings.
    """
    root = data.tempdir("projects/lint")
    (root / "src/invalid.py.txt").rename(root / "src/invalid.py")
    (root / "src/rule_error.py.txt").rename(root / "src/rule_error.py")

    result = run_engtest(root, "lint", "--json")

    assert result.returncode == 2, result.stderr
    report = json.loads(result.stdout)
    assert len(report["errors"]) == 2
    assert report["errors"][0].startswith("src/invalid.py:2:")
    assert report["errors"][1] == "src/rule_error.py:5:1: one_line (abort): SystemExit: 0"
    assert [item["function"] for item in report["violations"]] == [
        "before",
        "after",
        "second",
        "first",
    ]
