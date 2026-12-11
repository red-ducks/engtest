"""
Display the latest published run's coverage in the terminal.
"""

import hashlib
import json
import pathlib
import stat
import tempfile
import tokenize
from collections import defaultdict
from io import BytesIO
from typing import NotRequired, TypedDict

from coverage import Coverage
from coverage.exceptions import CoverageException
from rich import box
from rich.console import Console, Group
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from engtest.coverage_artifact import Arc, has_branch_attribution, source_label


class SavedFileCoverage(TypedDict):
    sha256_at_export: str
    contexts: dict[str, list[int]]
    possible_branches: NotRequired[list[Arc] | None]
    observed_branches: NotRequired[dict[str, list[Arc]]]
    observed_arcs: NotRequired[dict[str, list[Arc]]]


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
            if file is None:
                report = _coverage_table(root, title, files, console.encoding)
            else:
                report = _source_report(root, file, title, files, console.encoding)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    console.print(report if report is not None else "No coverage stats available")


def _saved_coverage(
    root: pathlib.Path,
) -> tuple[str, dict[str, list[SavedFileCoverage]]] | None:
    """
    Load observations from the latest published run and describe its scope.
    """
    manifest = _latest_manifest(root / ".engtest" / "runs")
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
    files: dict[str, list[SavedFileCoverage]] = defaultdict(list)
    for shard in artifact["shards"]:
        for name, file in shard["files"].items():
            files[name].append(file)
    if not files:
        return None

    labels = ["Saved coverage"]
    if status == "partial":
        labels.append("Partial run")
    if run.get("target") is not None:
        labels.append("Targeted run")
    elif artifact.get("test_scope") == "selected":
        labels.append("Affected tests")
    return " / ".join(labels), files


def _coverage_table(
    root: pathlib.Path,
    title: str,
    files: dict[str, list[SavedFileCoverage]],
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
            digest = observations[0]["sha256_at_export"]
            line = branch = _percentage(0, 0)
            if all(file["sha256_at_export"] == digest for file in observations):
                snapshot = directory / f"{index}.py"
                line = _line_percentage(analysis, root / name, snapshot, digest, observations)
                branch = _branch_percentage(observations)
            table.add_row(Text(_terminal_text(name, encoding)), line, branch)
    return table


def _source_report(
    root: pathlib.Path,
    path: pathlib.Path,
    title: str,
    files: dict[str, list[SavedFileCoverage]],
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


def _read_report_source(source: pathlib.Path, label: str, observations: list[SavedFileCoverage]) -> bytes | Text:
    """
    Return source bytes matching every saved digest, or a display error.
    """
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


def _latest_manifest(runs: pathlib.Path) -> pathlib.Path | None:
    """
    Select the newest regular run manifest by modification time.
    """
    candidates = []
    for path in runs.glob("run-*/run.json"):
        try:
            info = path.stat(follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            candidates.append((info.st_mtime_ns, path))
    latest = max(candidates, default=None)
    return latest[1] if latest is not None else None


def _line_percentage(
    analysis: Coverage,
    source: pathlib.Path,
    snapshot: pathlib.Path,
    digest: str,
    files: list[SavedFileCoverage],
) -> Text:
    """
    Measure line coverage from a verified copy of the source on disk.
    """
    try:
        if not source.is_file():
            return _percentage(0, 0)
        content = source.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            return _percentage(0, 0)
        statements, missing = _analyze_lines(analysis, snapshot, content, files)
    except (CoverageException, OSError, ValueError):
        return _percentage(0, 0)
    return _percentage(len(statements) - len(missing), len(statements))


def _analyze_lines(
    analysis: Coverage,
    snapshot: pathlib.Path,
    content: bytes,
    files: list[SavedFileCoverage],
) -> tuple[set[int], set[int]]:
    """
    Analyze a source snapshot with line observations from all its workers.
    """
    snapshot.write_bytes(content)
    lines = {line for file in files for hits in file["contexts"].values() for line in hits}
    analysis.get_data().add_lines({str(snapshot): lines})
    _, statements, _, missing, _ = analysis.analysis2(str(snapshot))
    return set(statements), set(missing)


def _branch_percentage(files: list[SavedFileCoverage]) -> Text:
    """
    Measure covered branch exits across the supplied observations.
    """
    exits = _branch_exits(files)
    if exits is None:
        return _percentage(0, 0)
    possible, observed = exits
    return _percentage(len(possible & observed), len(possible))


def _branch_exits(files: list[SavedFileCoverage]) -> tuple[set[Arc], set[Arc]] | None:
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


def _has_branch_attribution(file: SavedFileCoverage) -> bool:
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
