"""
Persist run diagnostics for inspection and replay.
"""

import dataclasses
import json
import os
import pathlib
import platform
import sys
import tempfile

from engtest.execution import RunResult
from engtest.failures import AssertionDetails


@dataclasses.dataclass(frozen=True)
class TracePaths:
    tests: dict[int, str] = dataclasses.field(default_factory=dict)
    discovery_errors: dict[int, str] = dataclasses.field(default_factory=dict)


def write_diagnostics(run: RunResult) -> TracePaths:
    """
    Write a run manifest and individual traces. Use a unique directory so each
    reported path continues to identify the same failure.
    """
    runs = run.root / ".engtest" / "runs"
    runs.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory = pathlib.Path(tempfile.mkdtemp(prefix="run-", dir=runs))
    paths = TracePaths()
    tests = []
    for index, result in enumerate(run.tests):
        failure = result.failure
        record = {
            "id": result.id,
            "duration": result.duration,
            "status": "failed" if result.failed else "passed",
        }
        if not result.failed:
            record.update(dataclasses.asdict(result.output))
        else:
            trace = directory / f"f{len(paths.tests) + 1:03}.json"
            cleanup = {}
            if result.cleanup_failures:
                cleanup["cleanup_failures"] = [
                    {
                        "exceptions": error.exceptions,
                        "traceback": error.traceback,
                    }
                    for error in result.cleanup_failures
                ]
            _write_json(
                trace,
                {
                    **record,
                    **dataclasses.asdict(result.output),
                    "run": "run.json",
                    "call_site": result.call_site,
                    "data_files": result.data_files,
                    "assertion": _assertion_data(result.assertion),
                    "exceptions": failure.exceptions if failure is not None else [],
                    "traceback": failure.traceback if failure is not None else None,
                    **cleanup,
                },
            )
            record["trace"] = trace.name
            paths.tests[index] = trace.relative_to(run.root).as_posix()
        tests.append(record)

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

    _write_json(
        directory / "run.json",
        {
            "schema_version": 1,
            "cwd": str(run.root),
            "target": run.target,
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
    return paths


def _write_json(path: pathlib.Path, data: dict[str, object]) -> None:
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.write("\n")


def _assertion_data(assertion: AssertionDetails | None) -> dict[str, object] | None:
    if assertion is None:
        return None
    data = dataclasses.asdict(assertion)
    if not assertion.diff:
        del data["diff"]
    return data
