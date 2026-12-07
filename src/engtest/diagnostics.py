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


def write_diagnostics(run: RunResult) -> None:
    """
    Write a run manifest and individual traces. Use a unique directory so each
    reported path continues to identify the same failure.
    """
    runs = run.root / ".engtest" / "runs"
    runs.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory = pathlib.Path(tempfile.mkdtemp(prefix="run-", dir=runs))
    failure_count = 0
    tests = []
    for result in run.tests:
        record = {
            "id": result.id,
            "duration": result.duration,
            "status": "passed" if result.failure is None else "failed",
        }
        if result.failure is None:
            record.update(dataclasses.asdict(result.output))
        else:
            failure_count += 1
            trace = directory / f"f{failure_count:03}.json"
            _write_json(
                trace,
                {
                    **record,
                    **dataclasses.asdict(result.output),
                    "run": "run.json",
                    "traceback": "".join(result.failure.format()),
                },
            )
            record["trace"] = trace.name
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
                "run": "run.json",
                "traceback": "".join(failure.format()) if failure is not None else None,
            },
        )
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


def _write_json(path: pathlib.Path, data: dict[str, object]) -> None:
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.write("\n")
