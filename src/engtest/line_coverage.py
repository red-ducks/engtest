"""
Collect synchronous line observations for engtest's run-local coverage artifact.
"""

import contextlib
import dataclasses
import hashlib
import inspect
import pathlib
import sys
import threading
import warnings
from collections.abc import Generator
from typing import TYPE_CHECKING, TypedDict

from coverage import Coverage
from coverage.exceptions import CoverageException, CoverageWarning

if TYPE_CHECKING:
    from engtest.discovery import TestCase


class FileLines(TypedDict):
    sha256_at_export: str
    contexts: dict[str, list[int]]


class CoverageShard(TypedDict):
    id: str
    files: dict[str, FileLines]


@dataclasses.dataclass
class RunCoverage:
    roots: list[str]
    workers: int
    shards: list[CoverageShard] = dataclasses.field(default_factory=list)
    unavailable: str | None = None
    partial_reason: str | None = None


class SerialCollector:
    def __init__(self, root: pathlib.Path, target: str | None):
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

    @contextlib.contextmanager
    def collect(self) -> Generator[None]:
        if sys.gettrace() or threading.gettrace() or Coverage.current() is not None:
            self.reason = "another tracer is active"
            yield
            return
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", CoverageWarning)
                cov = Coverage(
                    data_file=None,
                    config_file=False,
                    source_dirs=self.roots,
                    omit=["*/site-packages/*", "*/dist-packages/*"],
                    branch=False,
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
            self.switch("discovery")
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

    def switch(self, context: str) -> None:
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
        self.switch("case:" + test_id)
        try:
            yield
        finally:
            self.switch("runner")

    def result(self, workers: int, tests: list["TestCase"]) -> RunCoverage:
        result = RunCoverage(self.roots, workers)
        if workers > 1:
            result.unavailable = "parallel worker collection is not supported"
            return result
        if self.reason is not None or self._coverage is None:
            result.unavailable = self.reason or "collector did not start"
            return result
        try:
            files = self._files(self._coverage)
            result.shards.append(CoverageShard(id="serial", files=files))
            for test in tests:
                assert test.path is not None
                file = files.get(self._label(test.path.resolve()))
                if file is None or "case:" + test.id not in file["contexts"]:
                    result.partial_reason = (
                        f"Test Case source was not observed: {test.id}"
                    )
                    break
        except (CoverageException, OSError, RuntimeError, UnicodeError) as exc:
            result.unavailable = str(exc)
        return result

    def _label(self, path: pathlib.Path) -> str:
        if path.is_relative_to(self.root):
            return path.relative_to(self.root).as_posix()
        return path.as_posix()

    def _files(self, coverage: Coverage) -> dict[str, FileLines]:
        files: dict[str, FileLines] = {}
        data = coverage.get_data()
        for filename in sorted(data.measured_files()):
            contexts: dict[str, list[int]] = {}
            for line, owners in sorted(data.contexts_by_lineno(filename).items()):
                for owner in owners:
                    contexts.setdefault(owner or "runner", []).append(line)
            if contexts:
                path = pathlib.Path(filename)
                files[self._label(path)] = FileLines(
                    sha256_at_export=hashlib.sha256(path.read_bytes()).hexdigest(),
                    contexts=contexts,
                )
        return files
