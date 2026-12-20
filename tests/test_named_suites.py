"""
Validate named suite configuration and discovery boundaries.
"""

import pathlib
import shutil

from engtest import data, expect_error, param
from engtest.configuration import load_configuration
from engtest.discovery import discover

FIXTURES = pathlib.Path(__file__).parent / "data" / "named-suites"


# --- Tests ---


def test_default_suites_resolve_to_unique_directories() -> None:
    """
    Combine the directories from each default suite, retaining their project paths.
    """
    root = data.tempdir()
    shutil.copyfile(FIXTURES / "pyproject.toml", root / "pyproject.toml")
    (root / "tests" / "fast").mkdir(parents=True)
    (root / "integration").mkdir()
    config = load_configuration(root / "pyproject.toml")

    directories = config.suite_directories(config.default_suites)

    assert config.default_suites == ("unit", "integration")
    assert directories == (root / "tests", root / "tests" / "fast", root / "integration")


def test_suite_discovery_skips_links_and_deduplicates_overlaps() -> None:
    """
    Collect a nested file once and exclude linked files and directories.
    """
    root = data.tempdir()
    tests = root / "tests"
    fast = tests / "fast"
    fast.mkdir(parents=True)
    outside = root / "outside"
    outside.mkdir()
    external = outside / "test_external.py"
    shutil.copyfile(FIXTURES / "test_pass.py.txt", external)
    shutil.copyfile(FIXTURES / "test_pass.py.txt", fast / "test_fast.py")
    (tests / "linked_directory").symlink_to(outside, target_is_directory=True)
    (tests / "test_linked_file.py").symlink_to(external)

    discovery = discover(root, directories=(fast, tests), suite_scoped=True)

    assert discovery.errors == []
    assert [case.id for case in discovery.tests] == ["tests/fast/test_fast.py::test_pass"]


# --- Failures ---


@param('suites = "unit"', "tool.engtest.suites")
@param('suites.unit = "tests"', "nonempty array")
@param("suites.unit = []", "nonempty array")
@param("suites.unit = [true]", "nonempty array")
@param('suites.unit = ["missing"]', "existing project-relative directory")
@param('suites.unit = ["pyproject.toml"]', "existing project-relative directory")
@param('suites.unit = ["../tests"]', "project-relative directory")
@param('suites.unit = ["/"]', "project-relative directory")
@param('suites.unit = ["linked/subdir"]', "without symlinks")
@param('default-suites = "unit"', "tool.engtest.default-suites")
@param("default-suites = []", "tool.engtest.default-suites")
@param('default-suites = ["missing"]', "unknown suite 'missing'")
def test_invalid_named_suite_configuration(settings: str, message: str) -> None:
    """
    Report invalid defaults, suite definitions and directory paths.
    """
    root = data.tempdir()
    (root / "tests" / "subdir").mkdir(parents=True)
    (root / "linked").symlink_to(root / "tests", target_is_directory=True)
    file = root / "pyproject.toml"
    file.write_text(f"[tool.engtest]\n{settings}\n", encoding="utf-8")

    error = expect_error((TypeError if settings.startswith("suites =") else ValueError), load_configuration, file)

    assert message in str(error)


def test_suite_discovery_rejects_a_replaced_directory() -> None:
    """
    Keep a later directory within scope if an earlier import replaces it with a link.
    """
    root = data.tempdir()
    first, later, outside = (root / name for name in ("first", "later", "outside"))
    for directory in (first, later, outside):
        directory.mkdir()
    shutil.copyfile(FIXTURES / "test_replace_directory.py.txt", first / "test_replace_directory.py")
    shutil.copyfile(FIXTURES / "test_pass.py.txt", outside / "test_external.py")

    discovery = discover(root, directories=(first, later), suite_scoped=True)

    assert discovery.tests == []
    assert [error.path for error in discovery.errors] == ["later"]
