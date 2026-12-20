"""
Exercise the project rule for CLI exit-code assertion messages.
"""

from textwrap import indent

from engtest import param

CLI_TEST = "integration/cli/test_report.py"


# --- Tests ---


@param("tests/test_report.py", "test_report")
@param(CLI_TEST, "prepare_report")
def test_cli_exit_code_rule_scope(path: str, name: str) -> None:
    """
    Leave other suites and setup helpers outside the CLI assertion convention.
    """
    source = f"def {name}(root):\n    assert run_engtest(root).returncode == 0\n"
    from engtest.lint import check
    from lint.rules import cli_exit_code_message

    violations = check(cli_exit_code_message, source, path=path)

    assert violations == []


# --- Failures ---


def test_bare_cli_exit_code_assertion_reports_a_message() -> None:
    """
    Help contributors include command output when an exit code is unexpected.
    """
    source = """\
def test_report(root):
    result = run_engtest(root, "coverage")
    assert result.returncode == 0
"""
    from engtest.lint import check
    from lint.rules import cli_exit_code_message

    violations = check(cli_exit_code_message, source, path=CLI_TEST)

    assert [(item.function, item.message) for item in violations] == [
        (
            "test_report",
            "Include captured stderr and stdout in the exit-code assertion message.",
        )
    ]


@param("result = invoke_cli(root, 'times')\nassert result.returncode == 0", True)
@param("assert run_engtest(root, '--all').returncode == 0", True)
@param("outcome: CliResult = run_engtest(root)\nassert 5 == outcome.returncode", True)
@param("result = run_engtest(root)\nassert (\n    result.returncode == 1\n)", True)
@param(
    "result = run_engtest(root)\nassert result.returncode == 2, result.stderr + result.stdout",
    False,
)
@param("assert run_engtest(root).returncode == 0, 'coverage collection failed'", False)
@param("assert other_process.returncode == 0", False)
@param("assert run_engtest(root).stdout == 'PASS'", False)
@param("run_engtest = make_fake_runner()\nassert run_engtest(root).returncode == 0", False)
@param(
    "result = run_engtest(root)\nif retry:\n    result = other_process()\nassert result.returncode == 0",
    False,
)
@param(
    "result = run_engtest(root)\nmatch fallback:\n    case [result]: pass\nassert result.returncode == 0",
    False,
)
@param(
    "result = run_engtest(root)\nseen = [(result := item) for item in fallback]\nassert result.returncode == 0",
    False,
)
@param("if collect:\n    assert run_engtest(root).returncode == 0", False)
def test_cli_exit_code_assertion_shapes(body: str, should_report: bool) -> None:
    """
    Report only direct, unmessaged comparisons of results from the CLI helper.
    """
    source = f"def test_report(root):\n{indent(body, '    ')}\n"
    from engtest.lint import check
    from lint.rules import cli_exit_code_message

    violations = check(cli_exit_code_message, source, path=CLI_TEST)

    assert bool(violations) is should_report
