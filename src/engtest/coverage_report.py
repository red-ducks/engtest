"""
Display the latest published run's coverage in the terminal.
"""

import hashlib
import json
import pathlib
import stat
import tempfile
from collections import defaultdict
from typing import NotRequired, TypedDict

from coverage import Coverage
from coverage.exceptions import CoverageException
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from engtest.coverage_artifact import Arc


class SavedFileCoverage(TypedDict):
    sha256_at_export: str
    contexts: dict[str, list[int]]
    possible_branches: NotRequired[list[Arc] | None]
    observed_branches: NotRequired[dict[str, list[Arc]]]
    observed_arcs: NotRequired[dict[str, list[Arc]]]


def report_saved_coverage(root: pathlib.Path) -> None:
    """
    Render the latest saved observations without running tests or updating diagnostics.
    """
    console = Console()
    try:
        table = _coverage_table(root, console.encoding)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        table = None
    console.print(table if table is not None else "No coverage stats available")


def _coverage_table(root: pathlib.Path, encoding: str) -> Table | None:
    manifest = _latest_manifest(root / ".engtest" / "runs")
    if manifest is None:
        return None
    run = json.loads(manifest.read_bytes())
    coverage = run["coverage"]
    status = coverage.get("status")
    if status not in ("complete", "partial") or coverage.get("path") != "coverage.json":
        return None
    artifact = json.loads(manifest.with_name("coverage.json").read_bytes())
    if (artifact["schema_version"], artifact["mode"]) not in (
        (1, "lines"),
        (2, "branches"),
    ):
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
    table = Table(title=" / ".join(labels), box=box.ROUNDED, header_style="bold cyan")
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
                line = _line_percentage(
                    analysis, root / name, snapshot, digest, observations
                )
                branch = _branch_percentage(observations)
            label = name.encode(encoding, errors="backslashreplace").decode(encoding)
            table.add_row(Text(label), line, branch)
    return table


def _latest_manifest(runs: pathlib.Path) -> pathlib.Path | None:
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
    try:
        if not source.is_file():
            return _percentage(0, 0)
        content = source.read_bytes()
        if hashlib.sha256(content).hexdigest() != digest:
            return _percentage(0, 0)
        snapshot.write_bytes(content)
        lines = {
            line
            for file in files
            for hits in file["contexts"].values()
            for line in hits
        }
        analysis.get_data().add_lines({str(snapshot): lines})
        _, statements, _, missing, _ = analysis.analysis2(str(snapshot))
    except (CoverageException, OSError, ValueError):
        return _percentage(0, 0)
    return _percentage(len(statements) - len(missing), len(statements))


def _branch_percentage(files: list[SavedFileCoverage]) -> Text:
    branches = files[0].get("possible_branches")
    if not branches or any(
        file.get("possible_branches") != branches or not _has_branch_attribution(file)
        for file in files
    ):
        return _percentage(0, 0)
    possible = {tuple(arc) for arc in branches}
    observed = {
        tuple(arc)
        for file in files
        for arcs in file.get("observed_branches", {}).values()
        for arc in arcs
    }
    return _percentage(len(possible & observed), len(possible))


def _has_branch_attribution(file: SavedFileCoverage) -> bool:
    raw = file.get("observed_arcs", {})
    attributed = file.get("observed_branches", {})
    return file["contexts"].keys() <= raw.keys() == attributed.keys() and all(
        raw.values()
    )


def _percentage(covered: int, total: int) -> Text:
    if not total:
        return Text("-", style="dim")
    value = 100 * covered / total
    style = "red" if value < 50 else "yellow" if value < 80 else "green"
    return Text(f"{value:.1f}%", style=style)
