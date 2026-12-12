"""
Display saved suite coverage in the terminal.
"""

import hashlib
import json
import pathlib
import tempfile
import tokenize
from collections import defaultdict
from io import BytesIO

from coverage import Coverage
from coverage.exceptions import CoverageException
from rich import box
from rich.console import Console, Group
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from engtest.coverage_artifact import Arc, FileCoverage, has_branch_attribution, source_label
from engtest.coverage_snapshot import CoverageByFile, Snapshot, load_snapshot, verify_snapshot
from engtest.diagnostics import latest_manifest


def report_saved_coverage(root: pathlib.Path, file: pathlib.Path | None = None) -> None:
    """
    Render the latest saved observations without running tests or updating diagnostics.
    """
    console = Console()
    report: Table | Text | Group | None = None
    try:
        saved = _saved_coverage(root)
        if saved is not None:
            title, files = saved
            if not files:
                report = Text(f"{title} / No coverage stats available. Run engtest --all to refresh.")
            elif file is None:
                report = _coverage_table(root, title, files, console.encoding)
            else:
                report = _source_report(root, file, title, files, console.encoding)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    console.print(report if report is not None else "No coverage stats available")


def _saved_coverage(root: pathlib.Path) -> tuple[str, CoverageByFile] | None:
    """
    Prefer the suite snapshot and clearly identify older run-only evidence.
    """
    snapshot = load_snapshot(root)
    title = "Saved coverage"
    if snapshot is None:
        snapshot = _legacy_coverage(root)
        title = "Legacy run"
    if snapshot is None:
        return None
    if snapshot.incomplete:
        title += " / Incomplete"
    if snapshot.stale:
        title += " / Stale source"
    for name in snapshot.stale:
        snapshot.files[name] = []
    return title, snapshot.files


def _legacy_coverage(root: pathlib.Path) -> Snapshot | None:
    """
    Normalize older line-only and branch artifacts without importing them into suite state.
    """
    manifest = latest_manifest(root)
    if manifest is None:
        return None
    run = json.loads(manifest.read_bytes())
    coverage = run["coverage"]
    status = coverage.get("status")
    if status not in ("complete", "partial") or coverage.get("path") != "coverage.json":
        return None
    artifact = json.loads(manifest.with_name("coverage.json").read_bytes())
    version_and_mode = artifact["schema_version"], artifact["mode"]
    if version_and_mode not in ((1, "lines"), (2, "branches")):
        return None
    files: CoverageByFile = defaultdict(list)
    for shard in artifact["shards"]:
        for name, file in shard["files"].items():
            file.setdefault("observed_arcs", {})
            file.setdefault("observed_branches", {})
            file.setdefault("possible_branches", None)
            files[name].append(file)
    if not files:
        return None

    return verify_snapshot(root, files, incomplete=True)


def _coverage_table(
    root: pathlib.Path,
    title: str,
    files: CoverageByFile,
    encoding: str,
) -> Table:
    """
    Summarize coverage without combining observations from different source revisions.
    """
    table = Table(title=title, box=box.ROUNDED, header_style="bold cyan")
    table.add_column("File", overflow="fold")
    table.add_column("Line", justify="right", no_wrap=True)
    table.add_column("Branch", justify="right", no_wrap=True)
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
            table.add_row(Text(_terminal_text(name, encoding)), line, branch)
    return table


def _source_report(
    root: pathlib.Path,
    path: pathlib.Path,
    title: str,
    files: CoverageByFile,
    encoding: str,
) -> Group | Text:
    """
    Render annotated source if the current bytes match the saved observations.
    """
    try:
        source = (root / path).resolve()
    except (OSError, RuntimeError):
        return Text(f"Cannot resolve source path: {_terminal_text(str(path), encoding)}")
    name = source_label(root, source)
    label = _terminal_text(name, encoding)
    observations = files.get(name)
    if observations is None:
        return Text(f"No saved coverage for {label}")

    content = _read_report_source(source, label, observations)
    if isinstance(content, Text):
        return content

    try:
        source_encoding, _ = tokenize.detect_encoding(BytesIO(content).readline)
        code = content.decode(source_encoding)
        analysis = Coverage(data_file=None, config_file=False)
        with tempfile.TemporaryDirectory(prefix="engtest-report-") as temporary:
            snapshot = pathlib.Path(temporary).resolve() / "source.py"
            statements, missing = _analyze_lines(analysis, snapshot, content, observations)
    except (CoverageException, OSError, SyntaxError, ValueError):
        return Text(f"Cannot analyze saved source: {label}")
    return _source_listing(
        Text(f"{title} / {label}"),
        _terminal_text(code, encoding),
        statements,
        missing,
        _branch_exits(observations),
    )


def _read_report_source(source: pathlib.Path, label: str, observations: list[FileCoverage]) -> bytes | Text:
    """
    Return source bytes matching every saved digest, or a display error.
    """
    if not observations:
        return Text(f"Source differs from the saved run: {label}")
    digest = observations[0]["sha256_at_export"]
    try:
        if not source.is_file():
            return Text(f"Source unavailable: {label}")
        content = source.read_bytes()
    except OSError:
        return Text(f"Source unavailable: {label}")
    source_changed = hashlib.sha256(content).hexdigest() != digest
    if source_changed or any(file["sha256_at_export"] != digest for file in observations):
        return Text(f"Source differs from the saved run: {label}")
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
        marker = Text()
        if number in statements:
            marker = Text("missed", "red") if number in missing else Text("hit", "green")
        if number in annotations:
            line.append("  [", "dim")
            line.append(Text(", ", "dim").join(annotations[number]))
            line.append("]", "dim")
        listing.add_row(str(number), marker, line)
    if exits is None:
        return Group(title, listing, Text("Branch coverage unavailable", "dim"))
    return Group(title, listing)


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
    lines = {line for file in files for hits in file["contexts"].values() for line in hits}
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
    observed = {
        (start, end) for file in files for arcs in file.get("observed_branches", {}).values() for start, end in arcs
    }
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
    style = "red" if value < 50 else "yellow" if value < 80 else "#008a00"
    return Text(f"{value:.1f}%", style=style)
