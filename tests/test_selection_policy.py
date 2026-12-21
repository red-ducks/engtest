"""
Verify individually uncertain Test Cases.
"""

import pathlib

from engtest.discovery import TestCase
from engtest.git_snapshot import FileState
from engtest.selection import select
from engtest.selection_baseline import BASELINE_VERSION, Baseline, ProjectState


def test_missing_one_case_does_not_widen_an_unchanged_suite() -> None:
    """
    Run an unknown Test ID while skipping a case with unchanged evidence.
    """
    root = pathlib.Path.cwd()
    name = "test_sample.py"
    files = {name: FileState(digest="sample", index=None, executable=False)}
    known = TestCase(f"{name}::test_value[0]", lambda: None, root / name)
    unknown = TestCase(f"{name}::test_value[1]", lambda: None, root / name)
    baseline = Baseline(
        version=BASELINE_VERSION,
        environment="same",
        files=files,
        cases={known.id: [name]},
        discovery={},
    )

    selection = select(ProjectState(root, files, "same"), baseline, [known, unknown])

    assert selection.mode == "selected"
    assert set(selection.included) == {unknown.id}
    assert selection.skipped == 1
