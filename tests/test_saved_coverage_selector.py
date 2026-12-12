"""
Exercise saved Target filtering, including literal labels and recursive boundaries.
"""

import hashlib
import io
import json
import os
import re
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engtest import data, param


def project() -> Path:
    """
    Model Discovery and opposite branch outcomes in a saved legacy run.
    """
    root = data.tempdir()
    source = root / "subject.py"
    source.write_bytes((Path(__file__).parent / "data/saved-selector/subject.py.txt").read_bytes())
    folder = root / "tests"
    folder.mkdir()
    (root / "alias").symlink_to(folder, target_is_directory=True)
    first = "case:tests/test_math.py::test_choose[red]"
    second = "case:alias/test_math.py::test_choose[blue]"
    record = {
        "sha256_at_export": hashlib.sha256(source.read_bytes()).hexdigest(),
        "contexts": {"discovery": [1], first: [2, 3], second: [2, 4]},
        "possible_branches": [[2, 3], [2, 4]],
        "observed_arcs": {first: [[2, 3]], second: [[2, 4]]},
        "observed_branches": {first: [[2, 3]], second: [[2, 4]]},
    }
    saved = root / ".engtest/runs/run-fixture"
    saved.mkdir(parents=True)
    (saved / "run.json").write_text(json.dumps({"coverage": {"status": "complete", "path": "coverage.json"}}))
    payload = {"schema_version": 2, "mode": "branches", "shards": [{"files": {"subject.py": record}}]}
    (saved / "coverage.json").write_text(json.dumps(payload))
    return root


@param(".", "return 1", "return 2")
@param("alias", "return 2", "return 1")
@param("tests/test_math.py", "return 1", "return 2")
@param("tests/test_math.py::test_*[red]", "return 1", "return 2")
def test_selected_source(target: str, taken: str, missed: str) -> None:
    """
    Include one saved case and its branch attribution across supported target forms.
    """
    root = project()
    stream = io.StringIO()
    from engtest.coverage_report import report_saved_coverage

    with redirect_stdout(stream):
        report_saved_coverage(root, Path("subject.py"), test=target)
    output = stream.getvalue()

    assert re.search(rf"hit +{taken}$", output, re.MULTILINE)
    assert re.search(rf"missed +{missed}$", output, re.MULTILINE)
    assert "missed  def choose" in output
    assert "hit ->" in output and "missed ->" in output
    assert "Incomplete" in output


def test_rich_summary_preserves_row_label() -> None:
    """
    Display a parameter label that is also a Rich markup tag verbatim.
    """
    root = project()
    stream = io.StringIO()
    settings = {"TERM": "xterm-256color", "FORCE_COLOR": "1", "COLUMNS": "120"}
    from engtest.coverage_report import report_saved_coverage

    with (
        patch.dict(os.environ, settings, clear=True),
        patch.object(stream, "isatty", return_value=True),
        redirect_stdout(stream),
    ):
        report_saved_coverage(root, test="tests/test_math.py::test_choose[red]")
    output = re.sub(r"\x1b\[[0-9;]*m", "", stream.getvalue())

    assert "[red]" in output
    assert "50.0%" in output


def test_group_unions_case_branches_and_lines() -> None:
    """
    Union two selected cases while excluding Discovery's definition line.
    """
    root = project()
    artifact = next(root.glob(".engtest/runs/*/coverage.json"))
    artifact.write_text(artifact.read_text().replace("case:alias/", "case:tests/"))
    stream = io.StringIO()
    from engtest.coverage_report import report_saved_coverage

    with redirect_stdout(stream):
        report_saved_coverage(root, test="tests/test_math.py::test_choose")

    assert "subject.py  75.0%  100.0%" in stream.getvalue()


def test_selected_evidence_status() -> None:
    """
    Distinguish missing, unmatched and stale evidence without inventing zero coverage.
    """
    root = project()
    stream = io.StringIO()
    target = "tests/test_math.py"
    from engtest.coverage_report import report_saved_coverage

    with redirect_stdout(stream):
        report_saved_coverage(data.tempdir(), test=target)
        report_saved_coverage(root, test="tests/test_math.py::test_other")
        report_saved_coverage(root, Path("missing.py"), test=target)
        (root / "subject.py").write_text("# changed")
        report_saved_coverage(root, Path("subject.py"), test=target)
    missing, unmatched, incomplete, stale = stream.getvalue().splitlines()

    assert "No coverage stats" in missing
    assert "No matching saved Test ID" in unmatched
    assert "Incomplete" in incomplete and "No saved coverage for missing.py" in incomplete
    assert "Stale source" in stale
