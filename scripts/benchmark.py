"""
Benchmark the committed engtest checkout with isolated, reproducible trials.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import psutil


def _cpu() -> float:
    """
    Count CPU time for reaped children, including their waited-for descendants.
    """
    times = os.times()
    return times.children_user + times.children_system


def _sample(processes: list[psutil.Process], sampled_cpu: dict[psutil.Process, float]) -> int:
    """
    Sum current RSS and retain the latest CPU readings where child totals are unavailable.
    """
    rss = 0
    for process in processes:
        try:
            rss += process.memory_info().rss
            if os.name == "nt":
                times = process.cpu_times()
                sampled_cpu[process] = times.user + times.system
        except psutil.NoSuchProcess:
            continue
    return rss


def measure(command: list[str], root: Path, env: dict[str, str]) -> dict[str, float]:
    """
    Time the entire command and sample its process tree until exit.
    """
    seen = set()
    sampled_cpu: dict[psutil.Process, float] = {}
    peak_rss = peak_count = 0
    cpu = _cpu()
    start = time.perf_counter()
    with subprocess.Popen(command, cwd=root, env=env, stdout=sys.stderr) as run:
        parent = psutil.Process(run.pid)
        while True:
            processes = [parent, *parent.children(recursive=True)]
            seen.update(processes)
            rss = _sample(processes, sampled_cpu)
            peak_rss = max(peak_rss, rss)
            peak_count = max(peak_count, len(processes))
            try:
                run.wait(timeout=0.02)
                break
            except subprocess.TimeoutExpired:
                continue
    if run.returncode:
        raise subprocess.CalledProcessError(run.returncode, command)
    return {
        "wall_seconds": time.perf_counter() - start,
        "cpu_seconds": sum(sampled_cpu.values()) if os.name == "nt" else _cpu() - cpu,
        "peak_rss_bytes": peak_rss,
        "observed_processes": len(seen),
        "peak_processes": peak_count,
    }


def workload(paths: set[Path], scenario: str, defaults: int) -> dict[str, Any]:
    """
    Check how much work this invocation performed against the first default run.
    """
    if len(paths) != 1:
        raise ValueError(f"{scenario}: expected one new run.json, found {len(paths)}")
    (path,) = paths
    run = json.loads(path.read_text(encoding="utf-8"))
    selection = run["selection"]
    mode = selection["mode"]
    executed = len(run["tests"])
    skipped = selection["skipped"]
    same_total = executed + skipped == defaults
    expected = {
        "fresh": mode == "suite" and executed > 0 and skipped == 0,
        "unchanged": mode == "selected" and same_total and executed == 0,
        "edit": mode == "selected" and same_total and 0 < executed < defaults,
        "full": mode == "full" and executed > defaults and skipped == 0,
    }
    return {
        "executed": executed,
        "skipped": skipped,
        "mode": mode,
        "reason": selection["reason"],
        "workers": run["workers"],
        "resolved_workers": run["coverage"]["workers"],
        "unexpected": not expected[scenario],
    }


def medians(samples: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """
    Include every trial, even if automatic selection reran more cases than expected.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for sample in samples:
        grouped.setdefault(sample["scenario"], []).append(sample["metrics"])
    result = {}
    for scenario, rows in grouped.items():
        result[scenario] = {
            key: statistics.median(row[key] for row in rows) if value is not None else None
            for key, value in rows[0].items()
        }
    return result


def table(summary: dict[str, dict[str, Any]]) -> str:
    """
    Format one row of median measurements per scenario.
    """
    rows = ["Scenario     Wall (s)   CPU (s)    RSS (MiB)   Observed   Concurrent"]
    for scenario, row in summary.items():
        cpu = "N/A" if row["cpu_seconds"] is None else f"{row['cpu_seconds']:.2f}"
        rows.append(
            f"{scenario:<11} {row['wall_seconds']:>8.2f} {cpu:>9} {row['peak_rss_bytes'] / 2**20:>12.1f}"
            f" {row['observed_processes']:>10} {row['peak_processes']:>12}"
        )
    return "\n".join(rows)


def _trial(root: Path, revision: str, workers: str, seed: int) -> list[dict[str, Any]]:
    """
    Install committed HEAD once and keep its saved evidence local to this trial.
    """
    env = os.environ.copy()
    for key in (
        "VIRTUAL_ENV",
        "PYTHONPATH",
        "UV_PROJECT_ENVIRONMENT",
        "UV_PROJECT",
        "UV_WORKING_DIR",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
    ):
        env.pop(key, None)
    env.update(UV_PYTHON=sys.executable, PWD=str(root))
    subprocess.run(["git", "clone", "-q", "--no-checkout", ".", str(root)], env=env, check=True)
    subprocess.run(["git", "checkout", "-q", "--detach", revision], cwd=root, env=env, check=True)
    subprocess.run(["uv", "sync", "--locked"], cwd=root, env=env, check=True)

    source = root / "src/engtest/_expect_error.py"
    original = source.read_bytes()
    defaults = 0
    samples = []
    for scenario in ("fresh", "unchanged", "edit", "full"):
        command = ["uv", "run", "--locked", "engtest", "--seed", str(seed), "-n", workers]
        if scenario == "edit":
            source.write_bytes(original + b"\n    # Benchmark edit inside expect_error.\n")
        if scenario == "full":
            source.write_bytes(original)
            command.append("--all")
        manifests = ".engtest/runs/*/run.json"
        previous = set(root.glob(manifests))
        metrics = measure(command, root, env)
        details = workload(set(root.glob(manifests)) - previous, scenario, defaults)
        if scenario == "fresh":
            defaults = details["executed"]
        warning = "WARNING unexpected workload: " if details["unexpected"] else ""
        print(
            f"{warning}{scenario}: {details['executed']} executed, {details['skipped']} skipped, "
            f"{details['resolved_workers']} workers ({details['mode']}, {details['reason']})",
            flush=True,
        )
        samples.append({"scenario": scenario, **details, "metrics": metrics})
    return samples


def main() -> None:
    """
    Report independent trials of the commit selected at startup.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="run one trial instead of three")
    parser.add_argument("-n", "--workers", default="auto", help="worker count, default auto")
    parser.add_argument("--output", type=Path, default=Path(".engtest/benchmark.json"))
    args = parser.parse_args()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    seed = 42
    samples = []
    for trial in range(1, 2 if args.quick else 4):
        with tempfile.TemporaryDirectory() as directory:
            for sample in _trial(Path(directory), revision, args.workers, seed):
                samples.append({"trial": trial, **sample})
    summary = medians(samples)
    report = {
        "revision": revision,
        "python": sys.version,
        "platform": sys.platform,
        "cpu_method": "sampled" if os.name == "nt" else "child_cpu_times",
        "workers": args.workers,
        "seed": seed,
        "samples": samples,
        "medians": summary,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(table(summary))
    print(f"Saved {args.output}. Sampled peaks and counts can miss short processes. RSS can double-count shared pages.")


if __name__ == "__main__":
    main()
