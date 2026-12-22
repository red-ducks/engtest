"""
Translate Coverage.py branch reports into engtest's coverage coordinates.
"""

import json
import pathlib
import re
import tempfile
import warnings
from collections import defaultdict
from collections.abc import Iterable, Sequence

import coverage
from coverage import Coverage, CoverageData, FileReporter
from coverage.exceptions import CoverageException, CoverageWarning

from engtest.coverage_artifact import Arc, FileCoverage

# Only reuse internal reporter state on versions with verified semantics.
BRANCH_REUSE_SUPPORTED = coverage.version_info[:2] == (7, 18)

_REPORT_ERRORS = (
    CoverageException,
    CoverageWarning,
    OSError,
    ValueError,
    TypeError,
    KeyError,
    AssertionError,
)
_ADAPTER_ERRORS = _REPORT_ERRORS + (ImportError, AttributeError, RuntimeError)
_MAX_SNAPSHOTS = 128
_MAX_OBSERVATIONS = 256


def _configured_coverage() -> Coverage:
    """
    Apply the same exclusions for parsed snapshots and public reports.
    """
    # This Coverage instance only analyzes source snapshots. It never traces code.
    analysis = Coverage(data_file=None, config_file=False, branch=True)
    # Ignore user pragmas that suppress missed exits, retaining Coverage.py's
    # built-in structurally partial branches and default exclusions.
    analysis.set_option("report:partial_branches", [])
    return analysis


class BranchAnalyzer:
    def __init__(self) -> None:
        """
        Reuse parsed snapshots and identical paths for the lifetime of a collector.
        """
        self._snapshots: dict[str, tuple[FileReporter, list[Arc]]] = {}
        self._observations: dict[tuple[str, tuple[Arc, ...]], list[Arc]] = {}

    def analyze(self, sources: dict[str, bytes], files: dict[str, FileCoverage]) -> str | None:
        """
        Compute all attributions before publishing any of this export.
        """
        if not BRANCH_REUSE_SUPPORTED:
            return analyze_branches(sources, files)
        try:
            results = {name: self._branches(source, files[name]) for name, source in sources.items()}
        except _ADAPTER_ERRORS:
            return analyze_branches(sources, files)
        for name, (possible, observed) in results.items():
            files[name]["possible_branches"] = possible
            files[name]["observed_branches"] = observed
        return None

    def _branches(self, source: bytes, file: FileCoverage) -> tuple[list[Arc], dict[str, list[Arc]]]:
        """
        Keep each export's observed arcs independent of the cached source.
        """
        data = CoverageData(no_disk=True)
        try:
            digest = file["sha256_at_export"]
            reporter, branches = self._snapshot(source, digest, data)
            if not branches:
                return [], {owner: [] for owner in file["observed_arcs"]}

            observed = {}
            for owner, arcs in file["observed_arcs"].items():
                # Owners share the calculation, never the exported lists.
                key = digest, tuple(arcs)
                if key not in self._observations:
                    data.set_context(owner)
                    data.add_arcs({reporter.filename: arcs})
                    data.set_query_context(owner)
                    exits = _observed_exits(_branch_record(data, reporter), branches)
                    if len(self._observations) >= _MAX_OBSERVATIONS:
                        self._observations.pop(next(iter(self._observations)))
                    self._observations[key] = exits
                observed[owner] = self._observations[key].copy()
            return branches.copy(), observed
        finally:
            data.close(force=True)

    def _snapshot(self, source: bytes, digest: str, empty: CoverageData) -> tuple[FileReporter, list[Arc]]:
        """
        Parse an immutable snapshot once, while its temporary file exists.
        """
        if digest in self._snapshots:
            return self._snapshots[digest]

        # Internal APIs may be missing. Let the adapter fall back to public reports.
        from coverage.python import PythonFileReporter  # noqa: PLC0415

        with tempfile.TemporaryDirectory(prefix="engtest-branches-") as directory:
            path = pathlib.Path(directory).resolve() / "source.py"
            path.write_bytes(source)
            reporter = PythonFileReporter(str(path), _configured_coverage())
            empty.add_arcs({})
            possible = _possible_exits(_branch_record(empty, reporter))
        if len(self._snapshots) >= _MAX_SNAPSHOTS:
            self._snapshots.pop(next(iter(self._snapshots)))
        self._snapshots[digest] = reporter, possible
        return reporter, possible


def _branch_record(data: CoverageData, reporter: FileReporter) -> dict:
    """
    Ask Coverage.py's JSON analysis engine for just the file's branch fields.
    """
    # Import only inside the version-checked adapter with its ImportError fallback.
    from coverage.results import analysis_from_file_reporter  # noqa: PLC0415

    result = analysis_from_file_reporter(data, 0, reporter, reporter.filename)
    return {
        "summary": {"num_branches": result.numbers.n_branches},
        "executed_branches": _pairs(result.executed_branch_arcs()),
        "missing_branches": _pairs(result.missing_branch_arcs()),
    }


def _pairs(destinations: dict[int, list[int]]) -> list[Arc]:
    """
    Flatten the destinations grouped by source line into report coordinates.
    """
    return [(start, end) for start, ends in destinations.items() for end in ends]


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
    analysis = _configured_coverage()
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
            files[name]["possible_branches"] = _possible_exits(record)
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
        failure = _record_owner_exits(owner, branch_files, paths, files, observed)
        reason = reason or failure
    return reason


def _record_owner_exits(
    owner: str, branch_files: list[str], paths: dict[str, str], files: dict[str, FileCoverage], observed: dict
) -> str | None:
    """
    Keep valid exits for this owner even if another file has a malformed report.
    """
    reason = None
    for path in branch_files:
        name = paths[path]
        file = files[name]
        try:
            record = observed[pathlib.Path(path).name]
            file["observed_branches"][owner] = _observed_exits(record, file["possible_branches"])
        except (KeyError, TypeError, ValueError) as exc:
            reason = reason or f"Branch attribution unavailable for {name}: {exc}"
    return reason


def _possible_exits(record: dict) -> list[Arc]:
    """
    Verify that the static report accounts for every possible exit.
    """
    branches = _arcs(record["missing_branches"])
    if record["executed_branches"] or len(branches) != record["summary"]["num_branches"]:
        raise ValueError("incomplete possible branch list")
    return branches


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


def _arcs(records: Iterable[Sequence[int]]) -> list[Arc]:
    """
    Validate and deduplicate branch exits with a positive source line.
    """
    arcs = set()
    for start, end in records:
        invalid_types = type(start) is not int or type(end) is not int
        if invalid_types or start <= 0 or end == 0:
            raise ValueError("invalid arc in Coverage.py JSON branch report")
        arcs.add((start, end))
    return sorted(arcs)
