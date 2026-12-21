"""
Display saved suite coverage in the terminal.
"""

import fnmatch
import hashlib
import json
import pathlib
import sys
import tempfile
import tokenize
from collections import defaultdict
from collections.abc import Iterator
from io import BytesIO, StringIO

from coverage import Coverage
from coverage.exceptions import CoverageException
from rich import box
from rich.console import Console, Group
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from engtest.coverage_artifact import Arc, FileCoverage, has_branch_attribution, observed_lines, source_label
from engtest.coverage_snapshot import (
    CoverageByFile,
    Snapshot,
    case_owners,
    latest_scope,
    load_snapshot,
    retain_owners,
    verify_snapshot,
)
from engtest.diagnostics import run_manifests
from engtest.discovery import TEST_FILE_PATTERN, DiscoveryError, Target, skipped_directory_name, target_path
from engtest.reporting import terminal_label, use_colour


def report_saved_coverage(root: pathlib.Path, file: pathlib.Path | None = None, *, test: str | None = None) -> None:
    """
    Render the latest saved observations without running tests or updating diagnostics.
    """
    console = Console(file=sys.stdout) if use_colour(sys.stdout) else None
    report: Table | Group | str = "No coverage stats available"
    try:
        report = _render_saved(root, file, test, console)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        pass
    if console is None:
        print(report)
    else:
        console.print(Text(report) if isinstance(report, str) else report)


def _render_saved(
    root: pathlib.Path, file: pathlib.Path | None, test: str | None, console: Console | None
) -> Table | Group | str:
    """
    Keep selection status visible for source diagnostics and summary reports.
    """
    saved = _saved_coverage(root, test, file)
    if saved is None:
        return "No coverage stats available"
    title, files = saved
    if not files:
        return title if test is not None else f"{title} / No coverage stats available. Run engtest --all to refresh."
    if file is None:
        return _summary_report(root, title, files, console)
    report = _source_report(root, file, title, files, console)
    if not isinstance(report, str) or report.startswith(title):
        return report
    if test is not None or latest_scope(root) != "project":
        return f"{title} / {report}"
    return report


def _latest_coverage(root: pathlib.Path) -> tuple[str, Snapshot | None]:
    """
    Use legacy evidence only for projects that predate snapshots.
    """
    scope = latest_scope(root)
    snapshot = load_snapshot(root, scope=scope)
    title = "Saved coverage"
    if scope == "project" and snapshot is None:
        return "Legacy run", _legacy_coverage(root)
    if scope != "project" and snapshot is not None:
        label = "Default suites" if scope == "default" else "Named suite"
        title += f" / {label} {terminal_label(', '.join(snapshot.suites))}"
    return title, snapshot


def _saved_coverage(
    root: pathlib.Path, test: str | None, file: pathlib.Path | None
) -> tuple[str, CoverageByFile] | None:
    """
    Apply source validation and Test ID filters within the most recent scope.
    """
    title, snapshot = _latest_coverage(root)
    if snapshot is None:
        return None
    title = _snapshot_title(title, snapshot)
    if test is None:
        for name in snapshot.stale:
            snapshot.files[name] = []
        return title, snapshot.files

    title, selected = _selected_coverage(root, snapshot, title, test)
    if file is not None and snapshot.stale:
        name = source_label(root, (root / file).resolve())
        if name in snapshot.stale:
            return f"{title} / Source differs from the saved run: {terminal_label(name)}", {}
    return title, selected


def _snapshot_title(title: str, snapshot: Snapshot) -> str:
    """
    Flag incomplete and stale observations before adding selection details.
    """
    if snapshot.incomplete:
        title += " / Incomplete"
    if snapshot.stale:
        title += " / Stale source"
    return title


def _selected_coverage(root: pathlib.Path, snapshot: Snapshot, title: str, test: str) -> tuple[str, CoverageByFile]:
    """
    Match saved case owners without importing or executing test files.
    """
    target = Target.parse(test)
    title = f"{title} / {terminal_label(test)}"
    if isinstance(target, DiscoveryError):
        return f"{title} / {target.message}", {}
    path, directory = target_path(root, target)
    owners = {owner for owner in case_owners(snapshot.files) if _matches_owner(root, owner, path, directory, target)}
    if not owners:
        return f"{title} / No matching saved Test ID", {}
    return title, retain_owners(snapshot.files, owners)


def _matches_owner(root: pathlib.Path, owner: str, path: pathlib.Path, directory: bool, target: Target) -> bool:
    """
    Compare a saved Test ID with the Target's path, function pattern and literal row.
    """
    case = Target.parse(owner.removeprefix("case:"))
    if isinstance(case, DiscoveryError) or not case.path or not case.function_pattern:
        return False
    file = root / case.path
    function = case.function_pattern
    if not _valid_test(file, function):
        return False
    matches_path = _in_directory(file, path) if directory else file == path
    if not matches_path:
        return False
    return fnmatch.fnmatchcase(function, target.function_pattern or "*") and (
        target.row_label is None or target.row_label == case.row_label
    )


def _valid_test(file: pathlib.Path, function: str) -> bool:
    """
    Require a literal test function name and a discoverable file name.
    """
    return (
        function.startswith("test_") and function.isidentifier() and fnmatch.fnmatchcase(file.name, TEST_FILE_PATTERN)
    )


def _in_directory(file: pathlib.Path, path: pathlib.Path) -> bool:
    """
    Respect the same recursive boundaries as discovery beneath the selected directory.
    """
    parents = (parent for parent in file.parents if parent.is_relative_to(path) and parent != path)
    return file.is_relative_to(path) and not any(_skipped_directory(parent) for parent in parents)


def _skipped_directory(path: pathlib.Path) -> bool:
    """
    Apply recursive discovery exclusions below the selected directory.
    """
    return path.is_symlink() or skipped_directory_name(path.name) or (path / "pyvenv.cfg").is_file()


def _legacy_coverage(root: pathlib.Path) -> Snapshot | None:
    """
    Normalize older line-only and branch artifacts without importing them into suite state.
    """
    for _, manifest in sorted(run_manifests(root), reverse=True):
        run = json.loads(manifest.read_bytes())
        if not run.get("suites"):
            break
    else:
        return None
    coverage = run["coverage"]
    status = coverage.get("status")
    if status not in ("complete", "partial") or coverage.get("path") != "coverage.json":
        return None
    artifact = json.loads(manifest.with_name("coverage.json").read_bytes())
    version_and_mode = artifact["schema_version"], artifact["mode"]
    if version_and_mode not in ((1, "lines"), (2, "branches")):
        return None
    files = _legacy_files(artifact)
    if not files:
        return None

    return verify_snapshot(root, files, incomplete=True)


def _legacy_files(artifact: dict) -> CoverageByFile:
    """
    Supply missing branch fields for older observations while grouping shards by file.
    """
    files: CoverageByFile = defaultdict(list)
    for shard in artifact["shards"]:
        for name, file in shard["files"].items():
            file.setdefault("observed_arcs", {})
            file.setdefault("observed_branches", {})
            file.setdefault("possible_branches", None)
            files[name].append(file)
    return files


def _summary_report(
    root: pathlib.Path,
    title: str,
    files: CoverageByFile,
    console: Console | None,
) -> Table | str:
    """
    Present the same percentages in a plain listing or a Rich table.
    """
    rows = _coverage_rows(root, files)
    if console is None:
        lines = [title, "File  Line  Branch"]
        lines.extend(f"{terminal_label(name)}  {line.plain}  {branch.plain}" for name, line, branch in rows)
        return "\n".join(lines)
    table = Table(title=Text(title), box=box.ROUNDED, header_style="bold cyan")
    table.add_column("File", overflow="fold")
    table.add_column("Line", justify="right", no_wrap=True)
    table.add_column("Branch", justify="right", no_wrap=True)
    for name, line, branch in rows:
        table.add_row(Text(_terminal_text(name, console.encoding)), line, branch)
    return table


def _coverage_rows(
    root: pathlib.Path,
    files: CoverageByFile,
) -> Iterator[tuple[str, Text, Text]]:
    """
    Measure each file without combining observations from different source revisions.
    """
    analysis = Coverage(data_file=None, config_file=False)
    with tempfile.TemporaryDirectory(prefix="engtest-report-") as temporary:
        directory = pathlib.Path(temporary).resolve()
        for index, (name, observations) in enumerate(sorted(files.items())):
            content = _read_report_source(root / name, name, observations)
            line = branch = _percentage(0, 0)
            if isinstance(content, bytes):
                snapshot = directory / f"{index}.py"
                line = _line_percentage(analysis, content, snapshot, observations)
                branch = _branch_percentage(observations)
            yield name, line, branch


def _source_report(
    root: pathlib.Path,
    path: pathlib.Path,
    title: str,
    files: CoverageByFile,
    console: Console | None,
) -> Group | str:
    """
    Render annotated source if the current bytes match the saved observations.
    """
    try:
        source = (root / path).resolve()
    except (OSError, RuntimeError):
        return f"Cannot resolve source path: {_report_label(str(path), console)}"
    name = source_label(root, source)
    label = _report_label(name, console)
    observations = files.get(name)
    if observations is None:
        return f"No saved coverage for {label}"

    content = _read_report_source(source, label, observations)
    if isinstance(content, str):
        return content

    try:
        code, statements, missing = _analyze_source(content, observations)
    except (CoverageException, OSError, SyntaxError, ValueError):
        return f"Cannot analyze saved source: {label}"
    heading = f"{title} / {label}"
    exits = _branch_exits(observations)
    if console is None:
        return _plain_source_listing(heading, code, statements, missing, exits)
    return _source_listing(Text(heading), _terminal_text(code, console.encoding), statements, missing, exits)


def _analyze_source(content: bytes, observations: list[FileCoverage]) -> tuple[str, set[int], set[int]]:
    """
    Decode and analyze the same verified bytes for the source listing.
    """
    source_encoding, _ = tokenize.detect_encoding(BytesIO(content).readline)
    code = content.decode(source_encoding)
    analysis = Coverage(data_file=None, config_file=False)
    with tempfile.TemporaryDirectory(prefix="engtest-report-") as temporary:
        snapshot = pathlib.Path(temporary).resolve() / "source.py"
        statements, missing = _analyze_lines(analysis, snapshot, content, observations)
    return code, statements, missing


def _report_label(value: str, console: Console | None) -> str:
    """
    Keep plain report labels on one line and encodable by stdout.
    """
    if console is None:
        return terminal_label(value)
    return _terminal_text(value, console.encoding)


def _read_report_source(source: pathlib.Path, label: str, observations: list[FileCoverage]) -> bytes | str:
    """
    Return source bytes matching every saved digest, or a display error.
    """
    if not observations:
        return f"Source differs from the saved run: {label}"
    digest = observations[0]["sha256_at_export"]
    try:
        if not source.is_file():
            return f"Source unavailable: {label}"
        content = source.read_bytes()
    except OSError:
        return f"Source unavailable: {label}"
    source_changed = hashlib.sha256(content).hexdigest() != digest
    if source_changed or any(file["sha256_at_export"] != digest for file in observations):
        return f"Source differs from the saved run: {label}"
    return content


def _branch_annotations(exits: tuple[set[Arc], set[Arc]] | None) -> dict[int, list[Text]]:
    """
    Group branch outcomes by source line, listing line destinations before exits.
    """
    if exits is None:
        return {}
    annotations: dict[int, list[Text]] = defaultdict(list)
    possible, observed = exits
    for start, end in sorted(possible, key=lambda arc: (arc[0], arc[1] < 0, arc[1])):
        hit = (start, end) in observed
        status = "hit" if hit else "missed"
        destination = f"line {end}" if end > 0 else f"exit (line {-end})"
        annotations[start].append(Text(f"{status} -> {destination}", "green" if hit else "red"))
    return annotations


def _source_listing(
    title: Text,
    code: str,
    statements: set[int],
    missing: set[int],
    exits: tuple[set[Arc], set[Arc]] | None,
) -> Group:
    """
    Annotate highlighted source with executed and missed lines and branch exits.
    """
    annotations = _branch_annotations(exits)
    listing = Table.grid(padding=(0, 1))
    listing.add_column(justify="right", style="dim", no_wrap=True)
    listing.add_column(no_wrap=True)
    listing.add_column(overflow="fold")
    syntax = Syntax(code, "python", theme="ansi_dark", word_wrap=True, tab_size=8)
    lines = syntax.highlight(code).split("\n")
    for number, line in enumerate(lines, 1):
        marker = _line_marker(number, statements, missing)
        if number in annotations:
            line.append("  [", "dim")
            line.append(Text(", ", "dim").join(annotations[number]))
            line.append("]", "dim")
        listing.add_row(str(number), marker, line)
    if exits is None:
        return Group(title, listing, Text("Branch coverage unavailable", "dim"))
    return Group(title, listing)


def _plain_source_listing(
    title: str,
    code: str,
    statements: set[int],
    missing: set[int],
    exits: tuple[set[Arc], set[Arc]] | None,
) -> str:
    """
    Show each physical line with its coverage marks and no terminal controls.
    """
    annotations = _branch_annotations(exits)
    lines = [title]
    for number, line in enumerate(StringIO(code, newline=None), 1):
        marker = _line_marker(number, statements, missing).plain
        source = terminal_label(line.removesuffix("\n").expandtabs(8))
        if number in annotations:
            destinations = ", ".join(annotation.plain for annotation in annotations[number])
            source = f"{source}  [{destinations}]"
        prefix = f"{number}  {marker:<6}"
        lines.append(f"{prefix}  {source}" if source else prefix.rstrip())
    if exits is None:
        lines.append("Branch coverage unavailable")
    return "\n".join(lines)


def _line_marker(number: int, statements: set[int], missing: set[int]) -> Text:
    """
    Mark executable lines with their saved hit or missed status.
    """
    if number not in statements:
        return Text()
    return Text("missed", "red") if number in missing else Text("hit", "green")


def _terminal_text(value: str, encoding: str) -> str:
    """
    Preserve printable terminal output by escaping unencodable characters.
    """
    return value.encode(encoding, errors="backslashreplace").decode(encoding)


def _line_percentage(
    analysis: Coverage,
    content: bytes,
    snapshot: pathlib.Path,
    files: list[FileCoverage],
) -> Text:
    """
    Measure line coverage from a verified copy of the source on disk.
    """
    try:
        statements, missing = _analyze_lines(analysis, snapshot, content, files)
    except (CoverageException, OSError, ValueError):
        return _percentage(0, 0)
    return _percentage(len(statements) - len(missing), len(statements))


def _analyze_lines(
    analysis: Coverage,
    snapshot: pathlib.Path,
    content: bytes,
    files: list[FileCoverage],
) -> tuple[set[int], set[int]]:
    """
    Analyze a source snapshot with line observations from all its workers.
    """
    snapshot.write_bytes(content)
    lines = observed_lines(files)
    analysis.get_data().add_lines({str(snapshot): lines})
    _, statements, _, missing, _ = analysis.analysis2(str(snapshot))
    return set(statements), set(missing)


def _branch_percentage(files: list[FileCoverage]) -> Text:
    """
    Measure covered branch exits across the supplied observations.
    """
    exits = _branch_exits(files)
    if exits is None:
        return _percentage(0, 0)
    possible, observed = exits
    return _percentage(len(possible & observed), len(possible))


def _branch_exits(files: list[FileCoverage]) -> tuple[set[Arc], set[Arc]] | None:
    """
    Combine possible and observed exits when the shards agree on attribution.
    """
    branches = files[0].get("possible_branches")
    if branches is None or any(file.get("possible_branches") != branches for file in files):
        return None
    if not branches:
        return set(), set()
    if not all(_has_branch_attribution(file) for file in files):
        return None
    possible = {(start, end) for start, end in branches}
    contexts = (arcs for file in files for arcs in file.get("observed_branches", {}).values())
    observed = {(start, end) for arcs in contexts for start, end in arcs}
    return possible, observed


def _has_branch_attribution(file: FileCoverage) -> bool:
    """
    Verify that raw and normalized arcs account for every observed context.
    """
    return has_branch_attribution(
        file["contexts"],
        file.get("observed_arcs", {}),
        file.get("observed_branches", {}),
    )


def _percentage(covered: int, total: int) -> Text:
    """
    Format a coverage ratio with a dash when there are no opportunities.
    """
    if not total:
        return Text("-", style="dim")
    value = 100 * covered / total
    # Use an explicit green on terminals that support extended colours.
    if value < 50:
        style = "red"
    elif value < 80:
        style = "yellow"
    else:
        style = "#008a00"
    return Text(f"{value:.1f}%", style=style)
