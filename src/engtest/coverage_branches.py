"""
Translate Coverage.py branch reports into engtest's coverage coordinates.
"""

import json
import pathlib
import re
import tempfile
import warnings
from collections import defaultdict

from coverage import Coverage
from coverage.exceptions import CoverageException, CoverageWarning

from engtest.coverage_artifact import Arc, FileCoverage

_REPORT_ERRORS = (
    CoverageException,
    CoverageWarning,
    OSError,
    ValueError,
    TypeError,
    KeyError,
    AssertionError,
)


def analyze_branches(sources: dict[str, bytes], files: dict[str, FileCoverage]) -> str | None:
    """
    Report against exactly the source bytes identified by the export digests.
    """
    try:
        with tempfile.TemporaryDirectory(prefix="engtest-branches-") as directory:
            return _analyze(pathlib.Path(directory).resolve(), sources, files)
    except _REPORT_ERRORS as exc:
        return f"Branch analysis unavailable: {exc}"


def _analyze(directory: pathlib.Path, sources: dict[str, bytes], files: dict[str, FileCoverage]) -> str | None:
    """
    Analyze saved source bytes and attribute possible and observed exits.
    """
    # This Coverage instance only analyzes source snapshots. It never traces code.
    analysis = Coverage(data_file=None, config_file=False, branch=True)
    # Ignore user pragmas that suppress missed exits, retaining Coverage.py's
    # built-in structurally partial branches and default exclusions.
    analysis.set_option("report:partial_branches", [])
    data = analysis.get_data()
    # A static report can contain only files that were never executed.
    data.add_arcs({})
    paths: dict[str, str] = {}
    paths_by_owner: dict[str, list[str]] = defaultdict(list)
    for index, (name, source) in enumerate(sources.items()):
        path = directory / f"{index}.py"
        path.write_bytes(source)
        paths[str(path)] = name
        for owner, arcs in files[name]["observed_arcs"].items():
            data.set_context(owner)
            data.add_arcs({str(path): arcs})
            paths_by_owner[owner].append(str(path))

    report_path = directory / "report.json"
    reason = _record_possible_branches(analysis, report_path, paths, files)
    attribution_error = _record_observed_branches(analysis, report_path, paths, paths_by_owner, files)
    return reason or attribution_error


def _record_possible_branches(
    analysis: Coverage,
    report_path: pathlib.Path,
    paths: dict[str, str],
    files: dict[str, FileCoverage],
) -> str | None:
    """
    Record possible exits from the static report with all observations excluded.
    """
    static = _report(analysis, report_path, list(paths), r"(?!)")
    reason = None
    for path, name in paths.items():
        try:
            record = static[pathlib.Path(path).name]
            branches = _arcs(record["missing_branches"])
            if record["executed_branches"] or len(branches) != record["summary"]["num_branches"]:
                raise ValueError("incomplete possible branch list")
            files[name]["possible_branches"] = branches
        except (KeyError, TypeError, ValueError) as exc:
            reason = reason or f"Branch analysis unavailable for {name}: {exc}"
    return reason


def _record_observed_branches(
    analysis: Coverage,
    report_path: pathlib.Path,
    paths: dict[str, str],
    paths_by_owner: dict[str, list[str]],
    files: dict[str, FileCoverage],
) -> str | None:
    """
    Record each owner's observed exits against the verified static exit lists.
    """
    reason = None
    for owner, observed_paths in paths_by_owner.items():
        branch_files = _prepare_branch_files(owner, observed_paths, paths, files)
        if not branch_files:
            continue
        try:
            observed = _report(analysis, report_path, branch_files, r"\A" + re.escape(owner) + r"\Z")
        except _REPORT_ERRORS as exc:
            reason = reason or f"Branch attribution unavailable for {owner}: {exc}"
            continue
        for path in branch_files:
            name = paths[path]
            file = files[name]
            try:
                record = observed[pathlib.Path(path).name]
                file["observed_branches"][owner] = _observed_exits(record, file["possible_branches"])
            except (KeyError, TypeError, ValueError) as exc:
                reason = reason or f"Branch attribution unavailable for {name}: {exc}"
    return reason


def _observed_exits(record: dict, branches: list[Arc] | None) -> list[Arc]:
    """
    Verify that the report accounts for every possible exit and keep only those taken.
    """
    taken = set(_arcs(record["executed_branches"]))
    missing = set(_arcs(record["missing_branches"]))
    possible = set(branches or ())
    if record["summary"]["num_branches"] != len(possible) or not possible <= taken | missing:
        raise ValueError("incomplete observed branch list")
    # Coverage.py can report taken arcs into excluded suites.
    return sorted(taken & possible)


def _prepare_branch_files(
    owner: str,
    observed_paths: list[str],
    paths: dict[str, str],
    files: dict[str, FileCoverage],
) -> list[str]:
    """
    Select files needing attribution and record files with no possible exits.
    """
    branch_files = []
    for path in observed_paths:
        file = files[paths[path]]
        if file["possible_branches"]:
            branch_files.append(path)
        elif file["possible_branches"] == []:
            file["observed_branches"][owner] = []
    return branch_files


def _report(analysis: Coverage, outfile: pathlib.Path, paths: list[str], context: str) -> dict:
    """
    Read a Coverage.py JSON branch report filtered to the requested context.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CoverageWarning)
        analysis.json_report(morfs=paths, outfile=str(outfile), contexts=[context], ignore_errors=True)
    report = json.loads(outfile.read_text(encoding="utf-8"))
    if report["meta"]["format"] != 3 or report["meta"]["branch_coverage"] is not True:
        raise ValueError("incompatible Coverage.py JSON branch report")
    files = report["files"]
    if not isinstance(files, dict):
        raise TypeError("invalid files in Coverage.py JSON branch report")
    return {pathlib.Path(path).name: file for path, file in files.items()}


def _arcs(records: list[list[int]]) -> list[Arc]:
    """
    Validate and deduplicate branch exits with a positive source line.
    """
    arcs = set()
    for start, end in records:
        if type(start) is not int or type(end) is not int or start <= 0 or end == 0:
            raise ValueError("invalid arc in Coverage.py JSON branch report")
        arcs.add((start, end))
    return sorted(arcs)
