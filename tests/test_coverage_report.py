"""
Read saved coverage from isolated snapshots and legacy runs.
"""

import hashlib
import io
import os
import re
import shutil
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engtest import data, expect_error, param
from engtest.capture import CapturedOutput
from engtest.coverage_artifact import CoverageShard, FileCoverage, RunCoverage
from engtest.coverage_report import report_saved_coverage
from engtest.coverage_snapshot import load_snapshot, update_snapshot
from engtest.diagnostics import write_diagnostics
from engtest.execution import RunResult, TestResult
from engtest.failures import Failure
from engtest.selection import Selection

FIXTURES = Path(__file__).parent / "data" / "coverage-report"
PATH = "test_replace.py::test_path"
KEEP = "test_replace.py::test_keep"


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        """
        Simulate an interactive output stream.
        """
        return True


# --- Helpers ---


def terminal_coverage(root: Path, file: Path | None = None, /, **environment: str) -> str:
    """
    Observe coverage in a simulated terminal with forced colour.
    """
    stream = Terminal()
    settings = {
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
        "FORCE_COLOR": "1",
        "TTY_COMPATIBLE": "1",
        "COLUMNS": "80",
        **environment,
    }
    with patch.dict(os.environ, settings, clear=True), redirect_stdout(stream):
        report_saved_coverage(root, file)
    return stream.getvalue()


def coverage_percentages(output: str, filename: str) -> tuple[str, str]:
    """
    Extract the line and branch percentages for one row of the coverage table.
    """
    row = next(line for line in output.splitlines() if line.startswith(f"{filename}  "))
    _, lines, branches = row.rsplit(maxsplit=2)
    return lines, branches


def legacy_project() -> Path:
    """
    Copy a saved line-only run into a fresh project.
    """
    root = data.tempdir()
    legacy = FIXTURES / "legacy"
    saved = root / ".engtest" / "runs" / "run-legacy"
    shutil.copy(legacy / "source.py", root)
    saved.mkdir(parents=True)
    shutil.copy(legacy / "run.json", saved)
    shutil.copy(legacy / "coverage.json", saved)
    return root


def _remove_attribution(coverage: RunCoverage, remove: tuple[str, ...], empty_arcs: bool) -> None:
    """
    Simulate missing or empty branch evidence for one case.
    """
    source = coverage.shards[0]["files"]["production.py"]
    if "observed_arcs" in remove:
        del source["observed_arcs"]["case:" + PATH]
    if "observed_branches" in remove:
        del source["observed_branches"]["case:" + PATH]
    if empty_arcs:
        source["observed_arcs"]["case:" + PATH] = []


def report(root: Path, name: str | None = None, *, test: str | None = None) -> str:
    """
    Capture the redirected summary or annotated source.
    """
    stream = io.StringIO()
    with redirect_stdout(stream):
        report_saved_coverage(root, Path(name) if name else None, test=test)
    return stream.getvalue()


def project() -> Path:
    """
    Provide a branch with a return and an implicit exit.
    """
    root = data.tempdir()
    shutil.copy(FIXTURES / "production.py.txt", root / "production.py")
    shutil.copy(FIXTURES / "test_replace.py.txt", root / "test_replace.py")
    (root / ".engtest").mkdir()
    return root


def record(path: Path, contexts: dict[str, list[int]]) -> FileCoverage:
    """
    Record line hits and entry arcs before adding any conditional exits.
    """
    return FileCoverage(
        sha256_at_export=hashlib.sha256(path.read_bytes()).hexdigest(),
        contexts=contexts,
        observed_arcs={key: [(-1, hits[0])] for key, hits in contexts.items()},
        possible_branches=[],
        observed_branches={key: [] for key in contexts},
    )


def observations(root: Path, *, rerun: bool = False) -> RunCoverage:
    """
    Model a worker taking the early return, then a serial Target taking the exit.
    """
    owner = "case:" + PATH
    other = "case:" + KEEP
    exit_arc = (2, -1) if rerun else (2, 3)
    contexts = {"discovery": [1, 6], owner: [2] if rerun else [2, 3]}
    test_lines = {owner: [7]}
    if not rerun:
        contexts[other] = [7]
        test_lines[other] = [11]
    source = record(root / "production.py", contexts)
    source["possible_branches"] = [(2, 3), (2, -1)]
    source["observed_arcs"][owner].append(exit_arc)
    source["observed_branches"][owner] = [exit_arc]
    tests = record(root / "test_replace.py", test_lines)
    shard = CoverageShard(
        id="serial" if rerun else "worker-1", files={"production.py": source, "test_replace.py": tests}
    )
    coverage = RunCoverage([str(root)], 0 if rerun else 2, [shard])
    coverage.initial_digests = {name: file["sha256_at_export"] for name, file in shard["files"].items()}
    return coverage


def save_full_run(root: Path) -> None:
    """
    Publish observations for both cases.
    """
    results = [TestResult(name, 0, None) for name in (PATH, KEEP)]
    run = RunResult(root, None, None, 0, results, [], CapturedOutput())
    update_snapshot(run, observations(root), {PATH, KEEP})


# --- Tests ---


def test_coverage_reads_line_only_runs() -> None:
    """
    Display the calculated line percentage from a version 1 artifact.
    """
    root = legacy_project()

    result = report(root)

    assert "Legacy run" in result
    assert coverage_percentages(result, "source.py") == ("50.0%", "-")


def test_coverage_line_only_source() -> None:
    """
    Annotate line hits without branch information for a version 1 artifact.
    """
    root = legacy_project()

    source = report(root, "source.py")

    assert "Branch coverage unavailable" in source
    assert [line.split()[:2] for line in source.splitlines()[1:3]] == [
        ["1", "hit"],
        ["2", "missed"],
    ]


@param("CODEX_THREAD_ID")
@param("ENGTEST_OUTPUT")
def test_coverage_terminal_respects_plain_output(marker: str) -> None:
    """
    Keep the summary plain in a recognised agent or an explicitly plain terminal.
    """
    root = legacy_project()
    environment = {marker: "plain", "COLUMNS": "20"}

    summary = terminal_coverage(root, **environment)

    assert summary == "Legacy run / Incomplete\nFile  Line  Branch\nsource.py  50.0%  -\n"


@param("CODEX_THREAD_ID")
@param("ENGTEST_OUTPUT")
def test_coverage_source_respects_plain_output(marker: str) -> None:
    """
    Keep annotated source plain in agent and plain terminals.
    """
    root = legacy_project()
    environment = {marker: "plain", "COLUMNS": "20"}

    source = terminal_coverage(root, Path("source.py"), **environment)

    assert source.splitlines() == [
        "Legacy run / Incomplete / source.py",
        "1  hit     first = 1",
        "2  missed  second = 2",
        "Branch coverage unavailable",
    ]


def test_coverage_human_terminal_keeps_rich_output() -> None:
    """
    Keep the styled summary table in a human terminal.
    """
    root = legacy_project()

    summary = terminal_coverage(root)

    assert any(corner in summary for corner in ("╭", "┌"))
    assert "source.py" in summary
    assert re.search(r"\x1b\[33m *50\.0%\x1b\[0m", summary), summary


def test_coverage_human_terminal_styles_source() -> None:
    """
    Style hit and missed lines in a human terminal.
    """
    root = legacy_project()

    source = terminal_coverage(root, Path("source.py"))

    assert "Legacy run / Incomplete / source.py" in source
    assert "\x1b[32mhit" in source
    assert "\x1b[31mmissed" in source


def test_rerun_replaces_lines_and_branches_without_losing_skipped_hits() -> None:
    """
    Replace the worker's return while keeping the unselected case's hits.
    """
    root = project()
    save_full_run(root)
    run = RunResult(root, PATH, None, 0, [TestResult(PATH, 0, None)], [], CapturedOutput())

    update_snapshot(run, observations(root, rerun=True), {PATH})

    summary = report(root)
    source = report(root, "production.py")
    assert coverage_percentages(summary, "production.py") == ("80.0%", "50.0%")
    assert "missed -> line 3" in source
    assert "hit -> exit" in source


@param(("unit", "fast"), None, "Default suites unit, fast")
@param(("integration",), "integration", "Named suite integration")
def test_suite_report_isolated_from_project(suites: tuple[str, ...], override: str | None, label: str) -> None:
    """
    Read only the latest suite's hits in summaries, annotated source and filters.
    """
    root = project()
    save_full_run(root)
    results = [TestResult(PATH, 0, None)]
    run = RunResult(root, None, None, 0, results, [], CapturedOutput(), suites=suites, suite_override=override)

    update_snapshot(run, observations(root, rerun=True), {PATH})

    summary = report(root)
    source = report(root, "production.py", test=PATH)
    excluded = report(root, test=KEEP)
    missing = report(root, "missing.py")
    assert label in summary
    assert label in source
    assert label in excluded
    assert label in missing
    assert "No saved coverage" in missing
    assert coverage_percentages(summary, "production.py") == ("60.0%", "50.0%")
    assert "hit -> exit" in source
    assert "No matching saved Test ID" in excluded


@param({PATH}, "No matching saved Test ID")
@param({PATH, KEEP}, "production.py  ")
def test_skipped_defaults_report_only_discovered_cases(discovered: set[str], expected: str) -> None:
    """
    Project coverage seeds a narrower report even if every default case skipped.
    """
    root = project()
    save_full_run(root)
    previous = load_snapshot(root, verify_source=False)
    selection = Selection("selected", "unchanged", skipped=len(discovered))
    run = RunResult(root, None, None, 0, [], [], CapturedOutput(), selection=selection, suites=("unit",))
    coverage = RunCoverage([str(root)], 0, [CoverageShard(id="serial", files={})])

    update_snapshot(run, coverage, discovered, previous)

    summary = report(root)
    other = report(root, test=KEEP)
    assert "Default suites unit" in summary
    assert coverage_percentages(summary, "production.py")[1] == "50.0%"
    assert expected in other


def test_full_project_supersedes_default_evidence() -> None:
    """
    A newer project run replaces the default evidence available for selection.
    """
    root = project()
    run = RunResult(root, None, None, 0, [TestResult(PATH, 0, None)], [], CapturedOutput(), suites=("unit",))
    update_snapshot(run, observations(root, rerun=True), {PATH})
    default = load_snapshot(root, scope="default")

    save_full_run(root)

    summary = report(root)
    assert default is not None
    assert load_snapshot(root, scope="default") is None
    assert "Default suites" not in summary
    assert coverage_percentages(summary, "production.py") == ("100.0%", "50.0%")


def test_all_skipped_project_returns_to_project_reporting() -> None:
    """
    An explicit suite must not hide the next automatic project report.
    """
    root = project()
    save_full_run(root)
    previous = load_snapshot(root, verify_source=False)
    explicit = RunResult(
        root, None, None, 0, [TestResult(PATH, 0, None)], [], CapturedOutput(), suites=("unit",), suite_override="unit"
    )
    update_snapshot(explicit, observations(root, rerun=True), {PATH})
    selection = Selection("selected", "unchanged", skipped=2)
    run = RunResult(root, None, None, 0, [], [], CapturedOutput(), selection=selection)

    update_snapshot(run, RunCoverage([str(root)], 0, []), {PATH, KEEP}, previous)

    summary = report(root)
    assert "Named suite" not in summary
    assert coverage_percentages(summary, "production.py") == ("100.0%", "50.0%")


def test_unchanged_defaults_keep_discovery_coverage() -> None:
    """
    Keep worker Discovery hits when an unchanged run needs no workers.
    """
    root = project()
    results = [TestResult(name, 0, None) for name in (PATH, KEEP)]
    run = RunResult(root, None, None, 0, results, [], CapturedOutput(), suites=("unit",))
    measured = observations(root)
    source = measured.shards[0]["files"]["production.py"]
    source["contexts"]["discovery"] = [1]
    source["contexts"]["worker-discovery"] = [6]
    source["observed_arcs"]["worker-discovery"] = [(-1, 6)]
    source["observed_branches"]["worker-discovery"] = []
    update_snapshot(run, measured, {PATH, KEEP})
    before = report(root)
    previous = load_snapshot(root, verify_source=False, scope="default")
    selection = Selection("selected", "unchanged", skipped=2)
    skipped = RunResult(root, None, None, 0, [], [], CapturedOutput(), selection=selection, suites=("unit",))

    update_snapshot(skipped, RunCoverage([str(root)], 0, []), {PATH, KEEP}, previous)

    after = report(root)
    assert coverage_percentages(before, "production.py") == ("100.0%", "50.0%")
    assert after == before


# --- Failures ---


def test_coverage_without_a_saved_run() -> None:
    """
    A first lookup leaves the project untouched.
    """
    root = data.tempdir()

    result = report(root)

    assert result.strip() == "No coverage stats available"
    assert not (root / ".engtest").exists()


def test_coverage_rejects_saved_branches_after_source_changes() -> None:
    """
    Invalidate both percentages after a source edit.
    """
    root = project()
    save_full_run(root)
    (root / "production.py").write_text("# changed")

    summary = report(root)

    assert coverage_percentages(summary, "production.py") == ("-", "-")
    assert "Stale" in summary


def test_coverage_rejects_saved_source_after_changes() -> None:
    """
    Reject annotated source when the file has changed.
    """
    root = project()
    save_full_run(root)
    (root / "production.py").write_text("# changed")

    source = report(root, "production.py")

    assert source.strip() == "Source differs from the saved run: production.py"


@param(("observed_arcs", "observed_branches"), False)
@param(("observed_branches",), False)
@param((), True)
def test_coverage_reports_incomplete_branch_attribution(remove: tuple[str, ...], empty_arcs: bool) -> None:
    """
    Keep line percentages when saved branch attribution is incomplete.
    """
    root = project()
    coverage = observations(root)
    _remove_attribution(coverage, remove, empty_arcs)
    run = RunResult(root, None, None, 0, [TestResult(PATH, 0, None), TestResult(KEEP, 0, None)], [], CapturedOutput())
    write_diagnostics(run, coverage)

    summary = report(root)

    assert coverage_percentages(summary, "production.py") == ("100.0%", "-")


def test_renamed_test_file_invalidates_rerun_report() -> None:
    """
    Mark the rerun stale after renaming its test file.
    """
    root = project()
    save_full_run(root)
    run = RunResult(root, PATH, None, 0, [TestResult(PATH, 0, None)], [], CapturedOutput())
    update_snapshot(run, observations(root, rerun=True), {PATH})
    (root / "test_replace.py").rename(root / "test_renamed.py")

    renamed = report(root)

    assert "Stale" in renamed
    assert "production.py" not in renamed


def test_coverage_retains_cases_across_a_failed_target() -> None:
    """
    Mark a failed Target incomplete and preserve evidence outside it.
    """
    root = project()
    save_full_run(root)
    failure = Failure("AssertionError", "failed", "failed", None, "", [])
    run = RunResult(root, PATH, None, 0, [TestResult(PATH, 0, failure)], [], CapturedOutput())
    (root / ".engtest/runs/run-unpublished/run.json").mkdir(parents=True)

    update_snapshot(run, observations(root, rerun=True), {PATH})

    summary = report(root)
    source = report(root, "production.py")
    assert "Incomplete" in summary
    assert "Incomplete" in source
    assert coverage_percentages(summary, "production.py") == ("80.0%", "50.0%")
    assert "hit         return 3" in source


def test_failed_project_publication_keeps_default_report() -> None:
    """
    Preserve the default report when the project snapshot cannot be replaced.
    """
    root = project()
    run = RunResult(root, None, None, 0, [TestResult(PATH, 0, None)], [], CapturedOutput(), suites=("unit",))
    update_snapshot(run, observations(root, rerun=True), {PATH})
    (root / ".engtest/coverage-snapshot.json").mkdir()

    expect_error(OSError, save_full_run, root)

    summary = report(root)
    assert "Default suites unit" in summary
    assert coverage_percentages(summary, "production.py") == ("60.0%", "50.0%")
