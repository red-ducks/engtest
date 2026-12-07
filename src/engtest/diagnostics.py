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
import traceback

from engtest.execution import RunResult
from engtest.failures import exception_type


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
        record = {
            "id": result.id,
            "duration": result.duration,
            "status": "passed" if result.failure is None else "failed",
        }
        if result.failure is None:
            record.update(dataclasses.asdict(result.output))
        else:
            trace = directory / f"f{len(paths.tests) + 1:03}.json"
            _write_json(
                trace,
                {
                    **record,
                    **dataclasses.asdict(result.output),
                    "run": "run.json",
                    "call_site": result.call_site,
                    "assertion": dataclasses.asdict(result.assertion)
                    if result.assertion is not None
                    else None,
                    "exceptions": _exception_data(result.failure),
                    "traceback": "".join(result.failure.format()),
                },
            )
            record["trace"] = trace.name
            paths.tests[index] = trace.relative_to(run.root).as_posix()
        tests.append(record)

    errors = []
    for index, error in enumerate(run.discovery_errors):
        trace = directory / f"e{index + 1:03}.json"
        record = {"path": error.path, "message": error.message, "trace": trace.name}
        failure = error.traceback
        _write_json(
            trace,
            {
                "path": error.path,
                "message": error.message,
                "location": error.location,
                "run": "run.json",
                "exceptions": _exception_data(failure) if failure is not None else [],
                "traceback": "".join(failure.format()) if failure is not None else None,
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


def _exception_data(trace: traceback.TracebackException) -> list[dict[str, object]]:
    """
    Store the outer exception first and link related exceptions by list index.
    This keeps the JSON readable for long cause chains and exception groups.
    """
    traces = [trace]
    indices = {id(trace): 0}
    records: list[dict[str, object]] = []

    def index_of(other: traceback.TracebackException | None) -> int | None:
        if other is None:
            return None
        if id(other) not in indices:
            indices[id(other)] = len(traces)
            traces.append(other)
        return indices[id(other)]

    for exception in traces:
        records.append(
            {
                "type": exception_type(exception),
                "message": str(exception),
                "details": "".join(exception.format_exception_only()),
                "frames": [
                    {
                        "file": frame.filename,
                        "line": frame.lineno,
                        "function": frame.name,
                        "source": frame.line,
                        "locals": frame.locals or {},
                    }
                    for frame in exception.stack
                ],
                "cause": index_of(exception.__cause__),
                "context": index_of(exception.__context__),
                "children": [index_of(child) for child in exception.exceptions or ()],
            }
        )
    return records
