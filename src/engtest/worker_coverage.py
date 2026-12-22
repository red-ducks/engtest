"""
Checkpoint worker observations with each returned result, before pool shutdown.
"""

import pathlib
import re

from engtest.coverage_artifact import (
    Arc,
    CoverageShard,
    FileCoverage,
    RunCoverage,
    has_branch_attribution,
    missing_case_source,
)
from engtest.discovery import TestCase


class WorkerShards:
    def __init__(self, run: RunCoverage):
        """
        Track source digests and static branches already established by the run.
        """
        self.run = run
        self.by_id: dict[str, CoverageShard] = {}
        self.digests = {name: file["sha256_at_export"] for shard in run.shards for name, file in shard["files"].items()}
        self.possible_branches: dict[str, list[Arc]] = {
            name: branches
            for shard in run.shards
            for name, file in shard["files"].items()
            if (branches := file["possible_branches"]) is not None
        }

    def accept(self, pid: int, test: TestCase | None, part: RunCoverage | None) -> None:
        """
        Validate a worker contribution and merge it into that worker's saved shard.
        """
        worker = f"worker-{pid}"
        try:
            shard = self._validate(worker, test, part)
        except (
            AttributeError,
            LookupError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            self.run.partial_reason = self.run.partial_reason or f"{worker}: {exc}"
            return
        assert part is not None
        if worker not in self.by_id:
            self.by_id[worker] = CoverageShard(id=worker, files={})
            self.run.shards.append(self.by_id[worker])
        if self.run.unavailable:
            self.run.partial_reason, self.run.unavailable = self.run.unavailable, None
        if part.partial_reason:
            self.run.partial_reason = self.run.partial_reason or part.partial_reason
        self._merge(worker, shard)

    def _merge(self, worker: str, shard: CoverageShard) -> None:
        """
        Remember compatible source metadata and accumulate this worker's hits.
        """
        files = self.by_id[worker]["files"]
        for name, file in shard["files"].items():
            self.digests[name] = file["sha256_at_export"]
            if (branches := file["possible_branches"]) is not None:
                self.possible_branches[name] = branches
            if name not in files:
                files[name] = file
                continue
            _merge_observations(files[name], file)

    def _validate(self, worker: str, test: TestCase | None, part: RunCoverage | None) -> CoverageShard:
        """
        Verify shard compatibility and retain valid file records from this worker.
        """
        if part is None or len(part.shards) != 1 or part.unavailable:
            raise ValueError((part and part.unavailable) or "missing coverage shard")
        shard = part.shards[0]
        self._validate_metadata(worker, shard, part)
        compatible = self._compatible_files(shard, test, part)
        if test is None or part.partial_reason:
            return compatible
        prior = self.by_id.get(worker)
        part.partial_reason = missing_case_source(
            pathlib.Path(self.run.roots[0]),
            test,
            compatible["files"],
            prior_worker_files=prior["files"] if prior else {},
        )
        return compatible

    def _validate_metadata(self, worker: str, shard: CoverageShard, part: RunCoverage) -> None:
        """
        Reject unexpected workers and incompatible run metadata before processing files.
        """
        if worker not in self.by_id and len(self.by_id) >= self.run.workers:
            raise ValueError("unexpected worker shard")
        if part.workers != 1 or part.roots != self.run.roots or shard["id"] != worker:
            raise ValueError("incompatible coverage metadata")
        if part.partial_reason is not None and not isinstance(part.partial_reason, str):
            raise ValueError("invalid partial coverage reason")

    def _compatible_files(self, shard: CoverageShard, test: TestCase | None, part: RunCoverage) -> CoverageShard:
        """
        Keep observations only for sources matching the run's recorded digests.
        """
        allowed = {"worker-discovery", "runner"}
        if test is not None:
            allowed.add("case:" + test.id)
        compatible = CoverageShard(id=shard["id"], files={})
        for name, file in shard["files"].items():
            digest = _source_digest(name, file)
            if self.digests.get(name, digest) != digest:
                part.partial_reason = f"incompatible source digest for {name}"
                continue
            compatible["files"][name] = self._validate_observations(name, file, allowed, part)
        return compatible

    def _validate_observations(
        self, name: str, file: FileCoverage, allowed: set[str], part: RunCoverage
    ) -> FileCoverage:
        """
        Check per-file attribution and degrade conflicting branch data to partial.
        """
        _validate_contexts(name, file, allowed)
        branches = file["possible_branches"]
        if branches is not None and not _valid_arcs(branches):
            raise ValueError(f"invalid possible branches for {name}")
        raw = file["observed_arcs"]
        normalized = file["observed_branches"]
        incomplete = branches is None or not has_branch_attribution(file["contexts"], raw, normalized)
        if incomplete:
            part.partial_reason = part.partial_reason or f"incomplete branches for {name}"
        if any(not set(arcs).issubset(branches or ()) for arcs in normalized.values()):
            raise ValueError(f"invalid observed branches for {name}")
        if branches is not None and self.possible_branches.get(name, branches) != branches:
            part.partial_reason = f"incompatible possible branches for {name}"
            file = FileCoverage(**file)
            file["possible_branches"] = None
            file["observed_branches"] = {}
        return file


def _source_digest(name: str, file: FileCoverage) -> str:
    """
    Require a named source with a well-formed export digest.
    """
    if not isinstance(name, str) or not name:
        raise ValueError("invalid source path")
    digest = file["sha256_at_export"]
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError(f"invalid source digest for {name}")
    return digest


def _merge_observations(stored: FileCoverage, file: FileCoverage) -> None:
    """
    Combine line and branch observations for a file seen again by the same worker.
    """
    if stored["possible_branches"] is None:
        stored["possible_branches"] = file["possible_branches"]
    contexts = stored["contexts"]
    for owner, lines in file["contexts"].items():
        contexts[owner] = sorted(set(contexts.get(owner, ())).union(lines))
    for field in ("observed_arcs", "observed_branches"):
        for owner, arcs in file[field].items():
            stored[field][owner] = sorted(set(stored[field].get(owner, ())).union(arcs))


def _validate_contexts(name: str, file: FileCoverage, allowed: set[str]) -> None:
    """
    Reject unexpected owners and malformed line or arc observations.
    """
    _validate_lines(name, file, allowed)
    for field in ("observed_arcs", "observed_branches"):
        for owner, arcs in file[field].items():
            if owner not in allowed or not _valid_arcs(arcs, raw=field == "observed_arcs"):
                raise ValueError(f"invalid {field} for {name}")


def _validate_lines(name: str, file: FileCoverage, allowed: set[str]) -> None:
    """
    Require a nonempty list of positive line numbers for each owner.
    """
    for owner, lines in file["contexts"].items():
        invalid_context = owner not in allowed or not isinstance(lines, list) or not lines
        if invalid_context or any(type(n) is not int or n <= 0 for n in lines):
            raise ValueError(f"invalid observations for {name}")


def _valid_arcs(arcs: object, *, raw: bool = False) -> bool:
    """
    Only raw Coverage.py arcs can mark entry to or exit from an empty module at line zero.
    """
    return isinstance(arcs, list) and all(
        isinstance(arc, tuple)
        and len(arc) == 2
        and all(type(line) is int for line in arc)
        and (0 not in arc or (raw and arc in ((-1, 0), (0, -1))))
        for arc in arcs
    )
