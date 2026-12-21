"""
Evaluate project coverage minimums from complete run observations.
"""

import hashlib
import os
import pathlib
import stat
from collections.abc import Iterator
from decimal import MAX_EMAX, MIN_EMIN, Decimal, localcontext

from coverage import Coverage

from engtest.configuration import CoverageThresholds
from engtest.coverage_artifact import FileCoverage, RunCoverage, observed_lines
from engtest.coverage_branches import analyze_branches

_OMITTED_DIRS = {"__pycache__", "site-packages", "dist-packages"}


def source_digests(root: pathlib.Path, source: pathlib.Path) -> dict[str, str]:
    """
    Identify the in-scope sources before and after the run.
    """
    directory = root / source
    omitted = any(part.startswith(".") or part in _OMITTED_DIRS for part in source.parts)
    if omitted or directory.resolve(strict=True) != directory or not directory.is_dir():
        raise ValueError(f"expected a regular production directory: {source}")

    return {path.relative_to(root).as_posix(): _digest(path) for path in _production_files(directory)}


def _production_files(directory: pathlib.Path) -> Iterator[pathlib.Path]:
    """
    Yield regular Python files outside virtual environments and omitted directories.
    """

    def walk_error(error: OSError) -> None:
        """
        Abort the walk so a directory read failure cannot reduce the denominator.
        """
        raise error

    for parent, dirs, names in os.walk(directory, onerror=walk_error):
        if "pyvenv.cfg" in names:
            dirs.clear()
            continue
        dirs[:] = sorted(name for name in dirs if not name.startswith(".") and name not in _OMITTED_DIRS)
        yield from _python_files(parent, names)


def _python_files(parent: str, names: list[str]) -> Iterator[pathlib.Path]:
    """
    Include only visible regular Python files in a production directory.
    """
    for name in sorted(names):
        path = pathlib.Path(parent) / name
        if path.suffix == ".py" and not name.startswith(".") and stat.S_ISREG(path.lstat().st_mode):
            yield path


def unmet_thresholds(
    root: pathlib.Path,
    settings: CoverageThresholds,
    sources: dict[str, str],
    coverage: RunCoverage,
) -> list[str]:
    """
    Compare covered and reportable opportunities. Raise if either metric is unknown.
    """
    observations = _source_observations(coverage, sources)
    missed = []
    if settings.min_line is not None:
        covered, total = _line_counts(root, sources, observations)
        if message := _compare("Line", covered, total, settings.min_line):
            missed.append(message)
    if settings.min_branch is not None:
        covered, total = _branch_counts(root, sources, observations)
        if message := _compare("Branch", covered, total, settings.min_branch):
            missed.append(message)
    if source_digests(root, settings.source) != sources:
        raise ValueError("production source scope changed during the run")
    return missed


def _source_observations(coverage: RunCoverage, sources: dict[str, str]) -> dict[str, list[FileCoverage]]:
    """
    Include every source, even unexecuted files, and verify each observed digest.
    """
    observations: dict[str, list[FileCoverage]] = {name: [] for name in sources}
    records = (item for shard in coverage.shards for item in shard["files"].items())
    for name, file in records:
        if name not in sources:
            continue
        if file["sha256_at_export"] != sources[name]:
            raise ValueError(f"source changed during the run: {name}")
        observations[name].append(file)
    return observations


def _line_counts(
    root: pathlib.Path,
    sources: dict[str, str],
    observations: dict[str, list[FileCoverage]],
) -> tuple[int, int]:
    """
    Aggregate executable and observed statement counts over production sources.
    """
    analysis = Coverage(data_file=None, config_file=False)
    paths = {str(root / name): observed_lines(observations[name]) for name in sources}
    analysis.get_data().add_lines(paths)
    covered = total = 0
    for path in paths:
        _, statements, _, missing, _ = analysis.analysis2(path)
        total += len(statements)
        covered += len(statements) - len(missing)
    return covered, total


def _branch_counts(
    root: pathlib.Path,
    sources: dict[str, str],
    observations: dict[str, list[FileCoverage]],
) -> tuple[int, int]:
    """
    Count possible and observed exits, including branches in unexecuted sources.
    """
    unobserved = _unobserved_files(root, sources, observations)
    covered = total = 0
    for name in sources:
        files = observations[name] or [unobserved[name]]
        observed, possible = _file_branch_counts(name, files)
        covered += observed
        total += possible
    return covered, total


def _file_branch_counts(name: str, files: list[FileCoverage]) -> tuple[int, int]:
    """
    Count distinct executed exits against a shared set of possible branches.
    """
    branches = files[0]["possible_branches"]
    if branches is None or any(file["possible_branches"] != branches for file in files):
        raise ValueError(f"incompatible branch analysis for {name}")
    possible = len(branches)
    contexts = (arcs for file in files for arcs in file["observed_branches"].values())
    return len({arc for arcs in contexts for arc in arcs}), possible


def _unobserved_files(
    root: pathlib.Path, sources: dict[str, str], observations: dict[str, list[FileCoverage]]
) -> dict[str, FileCoverage]:
    """
    Analyze unexecuted sources so their exits count toward the branch total.
    """
    unobserved: dict[str, FileCoverage] = {
        name: FileCoverage(
            sha256_at_export=digest,
            contexts={},
            observed_arcs={},
            possible_branches=None,
            observed_branches={},
        )
        for name, digest in sources.items()
        if not observations[name]
    }
    if unobserved:
        reason = analyze_branches({name: (root / name).read_bytes() for name in unobserved}, unobserved)
        if reason:
            raise ValueError(reason)
    return unobserved


def _compare(metric: str, covered: int, total: int, minimum: Decimal) -> str:
    """
    Compare a coverage fraction to the minimum without rounding the percentage.
    """
    if not total:
        raise ValueError(f"no measurable {metric.lower()} opportunities")
    if covered == 0:
        below_minimum = minimum > 0
    else:
        # The product has at most this many coefficient digits.
        precision = len(minimum.as_tuple().digits) + len(str(total))
        with localcontext(prec=precision, Emin=MIN_EMIN, Emax=MAX_EMAX):
            below_minimum = covered * 100 < minimum * total
    if below_minimum:
        return f"{metric} coverage ({covered}/{total}) is below the minimum of {minimum}%"
    return ""


def _digest(path: pathlib.Path) -> str:
    """
    Identify the current contents of a coverage source.
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()
