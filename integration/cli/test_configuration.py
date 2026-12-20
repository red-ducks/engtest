"""
Configure execution order through the project's pyproject.toml.
"""

from engtest import data, param
from integration.cli_support import (
    PASSING_TEST,
    executed_ids,
    invoke_cli,
    read_run,
    run_engtest,
    write,
)

# --- Tests ---


@param('[project]\nname = "example"')
@param("[tool.engtest]")
@param("[tool.engtest]\nrandom_order = true")
def test_random_order_enabled_generates_a_seed(config: str) -> None:
    """
    Generate and record a Seed when random ordering is enabled.
    """
    root = data.tempdir()
    write(root, "pyproject.toml", config)
    write(root, "test_example.py", PASSING_TEST)

    result = run_engtest(root)

    assert result.returncode == 0, result.stderr + result.stdout
    assert isinstance(read_run(root)["seed"], int)


def test_explicit_seed_overrides_random_order_false() -> None:
    """
    Match default-config execution order when an explicit Seed overrides ordering.
    """
    root = data.tempdir()
    default_root = data.tempdir()
    write(root, "pyproject.toml", "[tool.engtest]", "random_order = false")
    for project in (root, default_root):
        write(
            project,
            "test_order.py",
            "def test_a():\n    pass\n",
            "def test_b():\n    pass\n",
            "def test_c():\n    pass\n",
        )
    default_result = run_engtest(default_root, "--seed", "1")

    result = run_engtest(root, "--seed", "1")

    assert result.returncode == 0, result.stderr + result.stdout
    assert default_result.returncode == 0, default_result.stderr
    assert read_run(root)["seed"] == 1
    assert executed_ids(root) == executed_ids(default_root)


# --- Failures ---


def test_random_order_false_runs_in_test_id_order_without_a_seed() -> None:
    """
    Preserve Test ID order and omit the Seed when random ordering is disabled.
    """
    root = data.tempdir()
    target = "suite/test_order.py"
    write(root, "pyproject.toml", "[tool.engtest]", "random_order = false")
    write(
        root,
        target,
        "def test_z():\n    pass\n",
        "def test_a():\n    assert False\n",
    )

    result = run_engtest(root, target)

    assert result.returncode == 1, result.stderr + result.stdout
    run = read_run(root)
    assert run["seed"] is None
    assert [test["id"] for test in run["tests"]] == [
        f"{target}::test_a",
        f"{target}::test_z",
    ]
    assert run["replay_args"] == ["--", target]
    assert "Seed:" not in result.stdout


@param('[tool.engtest]\nrandom_order = "false"', "tool.engtest.random_order")
@param("[tool.engtest]\nworkers = true", "tool.engtest.workers")
@param("[tool]\nengtest = false", "tool.engtest")
@param("[tool.engtest", "pyproject.toml")
def test_invalid_config_stops_before_discovery(config: str, setting: str) -> None:
    """
    Reject invalid configuration before importing any Test File.
    """
    root = data.tempdir()
    write(root, "pyproject.toml", config)
    write(root, "test_example.py", "raise AssertionError('imported')", PASSING_TEST)

    result = invoke_cli(root)

    assert result.returncode == 2, result.stderr + result.stdout
    assert "pyproject.toml" in result.stderr
    assert setting in result.stderr
    assert "imported" not in result.stderr
    assert not (root / ".engtest").exists()
