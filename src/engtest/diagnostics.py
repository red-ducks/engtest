"""
Persist run diagnostics for inspection and replay.
"""

import dataclasses
import json
import os
import pathlib
import platform
import stat
import sys
import tempfile

from engtest.coverage_artifact import RunCoverage, branch_artifact
from engtest.execution import RunResult, TestResult
from engtest.failures import AssertionDetails, Failure
from engtest.worker_plan import save_timings


@dataclasses.dataclass(frozen=True)
class TracePaths:
    tests: dict[int, str] = dataclasses.field(default_factory=dict)
    discovery_errors: dict[int, str] = dataclasses.field(default_factory=dict)


def run_manifests(root: pathlib.Path) -> list[tuple[int, pathlib.Path]]:
    """
    Find published regular run manifests and their modification times.
    """
    runs = root / ".engtest" / "runs"
    candidates = []
    for path in runs.glob("run-*/run.json"):
        try:
            info = path.stat(follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            candidates.append((info.st_mtime_ns, path))
    return candidates


def write_diagnostics(run: RunResult, coverage: RunCoverage) -> TracePaths:
    """
    Write a run manifest and individual traces. Use a unique directory so each
    reported path continues to identify the same failure.
    """
    runs = run.root / ".engtest" / "runs"
    runs.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory = pathlib.Path(tempfile.mkdtemp(prefix="run-", dir=runs))
    paths = TracePaths()
    tests = _test_records(run, directory, paths)
    errors = _discovery_error_records(run, directory, paths)
    coverage_info = _write_coverage(run, coverage, directory)
    _write_json(
        directory / "run.json.tmp",
        {
            "schema_version": 1,
            "coverage": coverage_info,
            "cwd": str(run.root),
            "target": run.target,
            "suites": run.suites,
            "selection": dataclasses.asdict(run.selection) if run.selection else None,
            "seed": run.seed,
            "workers": run.workers if run.workers is not None else "auto",
            "duration": run.duration,
            "python_version": platform.python_version(),
            "python_executable": sys.executable,
            "platform": sys.platform,
            "python_hash_seed": os.environ.get("PYTHONHASHSEED"),
            "replay_args": run.replay_args,
            "tests": tests,
            "discovery_errors": errors,
            "discovery_output": dataclasses.asdict(run.discovery_output),
        },
    )
    (directory / "run.json.tmp").replace(directory / "run.json")
    save_timings(run.root, run.tests)
    return paths


def _test_records(run: RunResult, directory: pathlib.Path, paths: TracePaths) -> list[dict[str, object]]:
    """
    Build run entries and write separate traces for failed Test Cases.
    """
    tests = []
    for index, result in enumerate(run.tests):
        record: dict[str, object] = {
            "id": result.id,
            "duration": result.duration,
            "status": "passed" if result.failure is None else "failed",
        }
        if result.failure is None:
            record.update(dataclasses.asdict(result.output))
            record["data_files"] = result.data_files
        else:
            trace = directory / f"f{len(paths.tests) + 1:03}.json"
            _write_failed_test_trace(trace, record, result, result.failure)
            record["trace"] = trace.name
            paths.tests[index] = trace.relative_to(run.root).as_posix()
        tests.append(record)
    return tests


def _discovery_error_records(run: RunResult, directory: pathlib.Path, paths: TracePaths) -> list[dict[str, str]]:
    """
    Save each Discovery Error trace and return the matching run entries.
    """
    errors = []
    for index, error in enumerate(run.discovery_errors):
        trace = directory / f"e{index + 1:03}.json"
        record = {"path": error.path, "message": error.message, "trace": trace.name}
        failure = error.failure
        _write_json(
            trace,
            {
                "path": error.path,
                "message": error.message,
                "location": error.location,
                "run": "run.json",
                "exceptions": failure.exceptions if failure is not None else [],
                "traceback": failure.traceback if failure is not None else None,
            },
        )
        paths.discovery_errors[index] = trace.relative_to(run.root).as_posix()
        errors.append(record)
    return errors


def _write_coverage(run: RunResult, coverage: RunCoverage, directory: pathlib.Path) -> dict[str, object]:
    """
    Publish available coverage and record whether the run had complete evidence.
    """
    coverage_info: dict[str, object] = {"workers": coverage.workers}
    selected = run.selection is not None and run.selection.mode == "selected"
    if coverage.unavailable is not None:
        coverage_info.update(status="uncollected", reason=coverage.unavailable)
        return coverage_info

    if coverage.partial_reason:
        coverage_info["reason"] = coverage.partial_reason
    elif any(test.used_subprocess for test in run.tests):
        coverage_info["reason"] = "cli.run subprocess coverage is not collected"
    elif selected:
        coverage_info["reason"] = "affected Test Cases only"
    elif run.suites:
        coverage_info["reason"] = "named suites only"
    partial = "reason" in coverage_info or _incomplete_run(run)
    coverage_info.update(status="partial" if partial else "complete", path="coverage.json")
    artifact = branch_artifact(coverage)
    if run.selection is not None:
        artifact["test_scope"] = run.selection.mode
    _write_json(directory / "coverage.json", artifact)
    return coverage_info


def _incomplete_run(run: RunResult) -> bool:
    """
    Empty runs, discovery errors and failed Test Cases preclude complete coverage.
    """
    return not run.tests or bool(run.discovery_errors) or any(result.failure for result in run.tests)


def _write_failed_test_trace(
    path: pathlib.Path, record: dict[str, object], result: TestResult, failure: Failure
) -> None:
    """
    Persist failure details and captured output alongside the run manifest.
    """
    _write_json(
        path,
        {
            **record,
            **dataclasses.asdict(result.output),
            "run": "run.json",
            "call_site": result.call_site,
            "data_files": result.data_files,
            "commands": [dataclasses.asdict(command) for command in result.commands],
            "assertion": _assertion_data(result.assertion),
            "exceptions": failure.exceptions,
            "traceback": failure.traceback,
        },
    )


def _write_json(path: pathlib.Path, data: dict[str, object]) -> None:
    """
    Write a readable UTF-8 JSON artifact with a trailing newline.
    """
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.write("\n")


def _assertion_data(assertion: AssertionDetails | None) -> dict[str, object] | None:
    """
    Serialize assertion details, omitting an empty structural diff.
    """
    if assertion is None:
        return None
    data = dataclasses.asdict(assertion)
    if not assertion.diff:
        del data["diff"]
    return data
