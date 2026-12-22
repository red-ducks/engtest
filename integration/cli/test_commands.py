import json

from engtest import cli, param
from integration.cli_support import ENGTEST, copy_python_project

CRASH = {"kind": "invoke", "argv": ["crash", "add"], "exit_code": None, "stdout": "starting\n", "stderr": "problem\n"}

# --- Failures ---


@param("0")
@param("2")
def test_failed_command_trace(workers: str) -> None:
    """
    Keep ordered command details separate from the test's own captured output.
    """
    root = copy_python_project("commands")

    result = cli.run(ENGTEST, "-n", workers, cwd=root, env={"SECRET": "child-only-secret"})
    raw = [path.read_text(encoding="utf-8") for path in root.glob(".engtest/runs/*/f*.json")]
    traces = {entry["id"].split("::")[-1]: entry for entry in map(json.loads, raw)}
    trace = traces["test_workflow"]
    first, last = trace["commands"]

    assert result.exit_code == 1, result.stderr + result.stdout
    assert trace["stdout"] == ""
    assert trace["assertion"]["source"] == "assert result.exit_code == 0"
    assert first["argv"] == ["git", "--version"]
    assert first["exit_code"] == 0
    assert first["cwd"] == last["cwd"]
    assert last["exit_code"] == 7
    assert last["stderr"] == "problem\n"
    assert last["stdout"].endswith("[truncated]")
    assert traces["test_missing"]["commands"][0]["exit_code"] is None
    assert traces["test_timeout"]["commands"][0]["timed_out"]
    assert traces["test_timeout"]["commands"][0]["stdout"] == "waiting\n"
    assert all("child-only-secret" not in text for text in raw)
    assert all(len(text) < 50000 for text in raw)
    assert traces["test_bad_env"]["exceptions"][0]["type"] == "ValueError"
    assert "executing Engtest Test Case" in traces["test_missing_context"]["traceback"]
    assert traces["test_crash"]["commands"][0].items() >= CRASH.items()
    assert "ValueError: boom" in traces["test_crash"]["traceback"]
