"""
Collect synchronous line and arc observations for engtest's run-local coverage artifact.
"""

import contextlib
import hashlib
import inspect
import pathlib
import sys
import threading
import warnings
from collections.abc import Generator
from typing import TYPE_CHECKING

from coverage import Coverage, CoverageData
from coverage.exceptions import CoverageException, CoverageWarning

from engtest._cli import bind_child_coverage
from engtest.child_coverage import ChildCoverage
from engtest.coverage_artifact import (
    Arc,
    CoverageShard,
    FileCoverage,
    RunCoverage,
    missing_case_source,
    source_label,
)
from engtest.coverage_branches import BranchAnalyzer

if TYPE_CHECKING:
    from engtest.discovery import TestCase


def tracing_active() -> bool:
    """
    Respect another tracer even when no fresh observations are expected.
    """
    return bool(sys.gettrace() or threading.gettrace() or Coverage.current() is not None)


class CoverageCollector:
    def __init__(self, root: pathlib.Path, target: str | None):
        """
        Set coverage roots, including a valid explicit Target outside the project.
        """
        self.root = root
        self.roots = [str(root)]
        if target:
            path = root / target.partition("::")[0]
            try:
                resolved = path.resolve(strict=True)
                directory = resolved if resolved.is_dir() else resolved.parent
                if not directory.is_relative_to(root):
                    self.roots.append(str(directory))
            except (OSError, ValueError, RuntimeError):
                pass  # Discovery reports invalid targets.
        self.reason: str | None = None
        self._coverage: Coverage | None = None
        self._trace = None
        self._branches = BranchAnalyzer()

    @contextlib.contextmanager
    def collect(self, initial_context: str = "discovery") -> Generator[None]:
        """
        Manage a C tracer for a collection session when no other tracer is active.
        """
        if tracing_active():
            self.reason = "another tracer is active"
            yield
            return
        try:
            self._start(initial_context)
        except (CoverageException, CoverageWarning, OSError, UnicodeError) as exc:
            self.reason = str(exc)
        try:
            yield
        finally:
            if self._coverage is not None:
                if Coverage.current() is self._coverage:
                    self._coverage.stop()
                else:
                    self.reason = "another collector took ownership during the run"

    def _start(self, initial_context: str) -> None:
        """
        Start the C tracer and restrict case attribution to the CLI thread.
        """
        with warnings.catch_warnings():
            warnings.simplefilter("error", CoverageWarning)
            cov = Coverage(
                data_file=None,
                config_file=False,
                source_dirs=self.roots,
                omit=["*/site-packages/*", "*/dist-packages/*"],
                branch=True,
            )
            cov.set_option("run:core", "ctrace")
            cov.set_option("run:disable_warnings", ["no-data-collected"])
            cov.start()
        self._coverage = cov
        self._trace = sys.gettrace()
        # Coverage.py can silently fall back to a Python trace method on
        # platforms without a C extension. sysmon installs no trace hook.
        if self._trace is None or inspect.ismethod(self._trace):
            self.reason = "the requested ctrace core is unavailable"
        # Explicit context switches are process-wide. Only the CLI thread
        # can attribute synchronous work to the currently running case.
        threading.settrace(None)
        self.switch(initial_context)

    def switch(self, context: str) -> None:
        """
        Switch attribution or record why the collector could not change context.
        """
        if self._coverage is None or self.reason is not None:
            return
        if self._trace is None or sys.gettrace() is not self._trace:
            self.reason = "coverage trace function changed during the run"
            return
        try:
            self._coverage.switch_context(context)
        except (CoverageException, OSError, UnicodeError) as exc:
            self.reason = str(exc)

    @contextlib.contextmanager
    def case(self, test_id: str) -> Generator[None]:
        """
        Attribute execution to one Test Case and then switch back to the runner.
        """
        context = "case:" + test_id
        self.switch(context)
        if self._coverage is not None and self.reason is None:
            bind_child_coverage(ChildCoverage(self.root, self._coverage, context))
        try:
            yield
        finally:
            self.switch("runner")

    def result(
        self,
        workers: int,
        tests: list["TestCase"],
        shard_id: str = "serial",
        *,
        drain: bool = False,
    ) -> RunCoverage:
        """
        Export a coverage shard and optionally drain observations for the next case.
        """
        result = RunCoverage(self.roots, workers)
        if shard_id == "serial" and workers > 1:
            result.unavailable = "parallel worker coverage was not supplied"
            return result
        if self.reason is not None or self._coverage is None:
            result.unavailable = self.reason or "collector did not start"
            return result
        try:
            data = self._coverage.get_data()
            files = self._export_files(data, result, drain=drain)
            result.shards.append(CoverageShard(id=shard_id, files=files))
            self._check_case_sources(tests, files, result)
        except (CoverageException, OSError, RuntimeError, UnicodeError) as exc:
            result.unavailable = str(exc)
        return result

    def _check_case_sources(self, tests: list["TestCase"], files: dict[str, FileCoverage], result: RunCoverage) -> None:
        """
        Preserve the first partial result when a Test Case lacks source observations.
        """
        for test in tests:
            if reason := missing_case_source(self.root, test, files):
                result.partial_reason = result.partial_reason or reason
                return

    def _export_files(self, data: CoverageData, result: RunCoverage, *, drain: bool) -> dict[str, FileCoverage]:
        """
        Clear query filters after export and optionally drain the observations.
        """
        try:
            has_arcs = data.has_arcs()
            files, sources = self._collect_sources(data, result, has_arcs)
            if not files or not has_arcs:
                return files
            if reason := self._branches.analyze(sources, files):
                result.partial_reason = result.partial_reason or reason
            return files
        finally:
            data.set_query_contexts(None)
            if drain:
                data.erase()

    def _collect_sources(
        self, data: CoverageData, result: RunCoverage, has_arcs: bool
    ) -> tuple[dict[str, FileCoverage], dict[str, bytes]]:
        """
        Convert measured source files into digest-labeled coverage records.
        """
        files: dict[str, FileCoverage] = {}
        sources: dict[str, bytes] = {}
        for filename in sorted(data.measured_files()):
            observations = _file_observations(data, filename, has_arcs)
            if observations is None:
                continue
            contexts, arcs = observations
            if not has_arcs:
                result.partial_reason = "Coverage.py did not collect arcs"
            path = pathlib.Path(filename)
            source = _read_source(path, result)
            if source is None:
                continue
            name = source_label(self.root, path)
            sources[name] = source
            files[name] = FileCoverage(
                sha256_at_export=hashlib.sha256(source).hexdigest(),
                contexts=contexts,
                observed_arcs=arcs,
                possible_branches=None,
                observed_branches={},
            )
        return files, sources


def _read_source(path: pathlib.Path, result: RunCoverage) -> bytes | None:
    """
    Mark the export partial when an observed source cannot be read.
    """
    try:
        return path.read_bytes()
    except OSError as exc:
        result.partial_reason = f"Could not read observed source: {exc}"
        return None


def _file_observations(
    data: CoverageData, filename: str, has_arcs: bool
) -> tuple[dict[str, list[int]], dict[str, list[Arc]]] | None:
    """
    Prefer arc destinations for line attribution and skip files with no observations.
    """
    owners_by_line = data.contexts_by_lineno(filename)
    if has_arcs:
        arcs = _observed_arcs(data, filename, owners_by_line)
        if not arcs:
            return None
        return _lines_from_arcs(arcs), arcs
    if owners_by_line:
        return _contexts_from_lines(owners_by_line), {}
    return None


def _contexts_from_lines(owners_by_line: dict[int, list[str]]) -> dict[str, list[int]]:
    """
    Invert Coverage.py's line observations into sorted lines per owner.
    """
    contexts: dict[str, list[int]] = {}
    for line, owners in sorted(owners_by_line.items()):
        for owner in owners:
            contexts.setdefault(owner or "runner", []).append(line)
    return contexts


def _observed_arcs(data: CoverageData, filename: str, owners_by_line: dict[int, list[str]]) -> dict[str, list[Arc]]:
    """
    Read observed arcs per context, including arcs without positive endpoints.
    """
    owners = {owner for names in owners_by_line.values() for owner in names}
    # A frame can exit without a line event. Those arcs have no positive
    # endpoint to associate with an owner through contexts_by_lineno.
    if any(start <= 0 and end <= 0 for start, end in data.arcs(filename) or ()):
        owners.update(data.measured_contexts())
    arcs: dict[str, list[Arc]] = {}
    try:
        for owner in sorted(owners):
            data.set_query_context(owner)
            if observed := data.arcs(filename):
                label = owner or "runner"
                arcs[label] = sorted(set(arcs.get(label, ())).union(observed))
    finally:
        data.set_query_contexts(None)
    return arcs


def _lines_from_arcs(arcs: dict[str, list[Arc]]) -> dict[str, list[int]]:
    """
    Derive executed line events by owner from positive arc destinations.
    """
    # CTrace adds a transition to each line event. Its source can belong to
    # another Test Case, for example when resuming a shared generator.
    contexts = {}
    for owner, observed in arcs.items():
        if lines := sorted({end for _, end in observed if end > 0}):
            contexts[owner] = lines
    return contexts


# Preserve the names used by the line collection stack.
LineCollector = CoverageCollector
SerialCollector = CoverageCollector
