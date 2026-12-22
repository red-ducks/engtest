"""
Command-line entry point for engtest.
"""

from __future__ import annotations

import pathlib
import sys
import time
from typing import Annotated, Literal

from cyclopts import App, CycloptsError, Group, Parameter, Token, validators
from cyclopts.completion.detect import detect_shell

from engtest._cli import Result, invoke, run
from engtest.configuration import WorkerCount, load_configuration
from engtest.exit_code import ExitCode
from engtest.progress import run_progress

__all__ = ["Result", "app", "invoke", "main", "run"]


class EngtestApp(App):
    def generate_completion(
        self, *, prog_name: str | None = None, shell: Literal["bash", "zsh", "fish"] | None = None
    ) -> str:
        """
        Allow a file Target in the position Cyclopts reserves for a subcommand.
        """
        if shell is None:
            shell = detect_shell()
        script = super().generate_completion(prog_name=prog_name, shell=shell)
        if shell == "bash":
            return script.replace("complete -F ", "complete -o default -F ", 1)
        if shell == "zsh":
            commands = "_describe -t commands 'command' commands"
            return script.replace(commands, f"{commands} || _files", 1)
        return script


app = EngtestApp(
    name="engtest",
    usage="Usage: engtest [OPTIONS] [TARGET]\n       engtest COMMAND [OPTIONS] [PATH]",
    help_format="plaintext",
    help_epilogue=(
        "Examples\n"
        "  engtest --all -n 4\n"
        "  engtest --suite integration\n"
        "  engtest --seed 42 tests/\n"
        "  engtest 'tests/test_math.py::test_add[0]'\n"
        "  engtest 'tests/test_math.py::test_*'\n"
        "  engtest times"
    ),
    group_parameters="Execution",
    version_flags=(),
    default_parameter=Parameter(negative=False, show_default=False, show_choices=False, allow_repeating=True),
    result_action="return_value",
    exit_on_error=False,
)
app.register_install_completion_command()
selection_group = Group("Selection", sort_key=0, validator=validators.MutuallyExclusive())


def main() -> ExitCode:
    """
    Map Cyclopts usage errors to the engtest command error status.
    """
    try:
        return app() or ExitCode.SUCCESS
    except CycloptsError:
        return ExitCode.DISCOVERY_ERROR


# Cyclopts' built-in version flag also matches literal targets after --.
@app.command(name="--version")
def _version_command() -> ExitCode:
    """
    Show the installed engtest version.
    """
    # Only version output needs package metadata.
    import importlib.metadata  # noqa: PLC0415

    print(importlib.metadata.version("engtest"))
    return ExitCode.SUCCESS


@app.command(
    name="lint",
    usage="Usage: engtest lint [-h] [--json] [TARGET]",
    group_parameters="Output",
    help_epilogue="Examples\n  engtest lint src/\n  engtest lint --json src/math.py",
)
def _lint_command(target: pathlib.Path | None = None, /, *, json: bool = False) -> ExitCode:
    """
    Check Python source with default and project lint rules.

    Args:
        target: Python file or directory. Defaults to the configured paths.
        json: Write violations and errors as JSON.
    """
    # Only lint needs LibCST.
    from engtest.lint._cli import run_lint  # noqa: PLC0415

    return ExitCode(run_lint(target, json))


@app.command(
    name="coverage",
    usage="Usage: engtest coverage [-h] [--test TARGET] [FILE]",
    help_epilogue="Examples\n  engtest coverage\n  engtest coverage src/math.py",
)
def _coverage_command(file: pathlib.Path | None = None, /, *, test: str | None = None) -> ExitCode:
    """
    Show saved suite coverage.

    Args:
        file: Annotate this source file. Omit it for the project summary.
        test: Limit coverage to saved Test Cases matching this Target.
    """
    # Defer Coverage.py and syntax highlighting.
    from engtest.coverage_report import report_saved_coverage  # noqa: PLC0415

    report_saved_coverage(pathlib.Path.cwd(), file, test=test)
    return ExitCode.SUCCESS


@app.command(
    name="lines",
    usage="Usage: engtest lines [-h] [PATH]",
    help_epilogue="Examples\n  engtest lines\n  engtest lines src/engtest\n  engtest lines README.md",
)
def _lines_command(path: pathlib.Path | None = None, /) -> ExitCode:
    """
    Count Python and Markdown lines without running project code.

    Args:
        path: Show per-file counts for this directory or file. Omit for a project overview.
    """
    # Load the line report only for this command.
    from engtest.lines_report import report_lines  # noqa: PLC0415

    return ExitCode(report_lines(pathlib.Path.cwd(), path))


def _parse_limit(_: object, tokens: tuple[Token, ...]) -> int:
    """
    Reject fractional limits before Cyclopts can round them.
    """
    value = tokens[0].value
    if not value.isdecimal():
        raise ValueError("expected a non-negative integer")
    return int(value)


@app.command(
    name="times",
    usage="Usage: engtest times [-h] [--limit N]",
    group_parameters="Output",
    help_epilogue="Examples\n  engtest times --limit 5\n  engtest times --limit 0",
)
def _times_command(*, limit: Annotated[int | None, Parameter(converter=_parse_limit)] = None) -> ExitCode:
    """
    List saved test times from slowest to fastest. The total and percentages
    include all cases in the measured run, even those outside the limit.

    Args:
        limit: Number of slowest cases to show. Defaults to 10. Use 0 for all.
    """
    # Defer timing reports until requested.
    from engtest.times_report import report_saved_times  # noqa: PLC0415

    report_saved_times(pathlib.Path.cwd(), limit=limit)
    return ExitCode.SUCCESS


def _parse_seed(_: object, tokens: tuple[Token, ...]) -> int:
    """
    Require a decimal integer without rounding fractional seeds.
    """
    try:
        return int(tokens[0].value)
    except ValueError:
        raise ValueError("expected an integer seed") from None


def _parse_workers(_: object, tokens: tuple[Token, ...]) -> WorkerCount:
    """
    Accept automatic selection or a non-negative worker count.
    """
    value = tokens[0].value
    if value == "auto":
        return "auto"
    try:
        count = int(value)
    except ValueError:
        count = -1
    if count < 0:
        raise ValueError('expected "auto" or a non-negative integer')
    return count


@app.default
def _run_command(
    target: Annotated[str | None, Parameter(group=selection_group)] = None,
    /,
    *,
    full: Annotated[bool, Parameter(name="--all", group=selection_group)] = False,
    suite: Annotated[str | None, Parameter(group=selection_group)] = None,
    seed: Annotated[int | None, Parameter(converter=_parse_seed)] = None,
    workers: Annotated[WorkerCount | None, Parameter(alias="-n", converter=_parse_workers)] = None,
) -> ExitCode:
    """
    Run the default suites, or the full project when no defaults are configured.

    Args:
        target: DIR | FILE[::FUNCTION_PATTERN[ROW]].
            A directory to search recursively or a test file.
            Use * in function patterns and an exact row label.
        full: Run the full suite regardless of defaults.
        suite: Run every test in this named suite.
        seed: Shuffle tests with this integer seed to replay a run.
        workers: Use auto (default) for up to four workers based on timings and available CPUs.
            0 or 1 runs serially. N >= 2 starts up to N workers.
    """
    return _run_tests(target, full, suite, seed, workers)


def _run_tests(
    target: str | None, full: bool, suite: str | None, seed: int | None, workers: WorkerCount | None
) -> ExitCode:
    """
    Apply project settings, execute the selected tests and publish diagnostics.
    """
    if not __debug__:
        print("Python optimization disables assert statements", file=sys.stderr)
        return ExitCode.DISCOVERY_ERROR

    start = time.perf_counter()
    root = pathlib.Path.cwd()
    config_path = root / "pyproject.toml"
    try:
        config = load_configuration(config_path, workers_override=workers)
        suites = config.default_suites if target is None and not full else ()
        if suite is not None:
            suites = (suite,)
        directories = config.suite_directories(suites or tuple(config.suites))
    except (OSError, TypeError, ValueError) as exc:
        print(f"{config_path}: {exc}", file=sys.stderr)
        return ExitCode.DISCOVERY_ERROR
    if not suites:
        directories = (root, *directories)
    with run_progress() as progress:
        # Load coverage and worker dependencies only after validating the run.
        from engtest import runner  # noqa: PLC0415

        scope = runner.RunScope(target, full, suite, suites, directories, start=start)
        result = runner.run_configured(root, scope, seed, config, progress)
    return runner.finish_run(result)
