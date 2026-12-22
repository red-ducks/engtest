---
title: Test a command-line app
---

## Test a Python entry point

Use `cli.invoke` for synchronous Python commands that can share an interpreter.

```python
import sys

from engtest import cli, data


def main():
    """
    Greet the named person.
    """
    print("Hello,", sys.argv[1])


def test_greeting():
    """
    Keep a name with spaces together.
    """
    result = cli.invoke(main, "Ada Lovelace", cwd=data.tempdir(), prog="hello")

    assert result == cli.Result(0, "Hello, Ada Lovelace\n", "")
```

Engtest calls `main()` with no parameters. `sys.argv[0]` defaults to the
callable's name (or its type name). Pass `prog` to override it. Return a
status as an integer or return `None` for success. `SystemExit` accepts the
same values. `SystemExit("bad input")` writes the message to stderr and
returns status 1. Other exceptions propagate with their traceback.

Engtest restores the directory, argument list, Python streams and
`os.environ` after each call. Text written to the temporary streams goes to
the result, separate from [capture](14-capture.md). Imports and other
global state persist. Use the worker's main thread only, with no concurrent
work accessing process state. Separate Engtest workers can run in parallel.

## Test a real command

Use `cli.run` for installed or external programs, startup, fresh imports,
binary or file descriptor writes, multiprocessing and hard timeouts.
Pass each argument separately, including arguments with spaces.
Reuse [one temporary directory](04-load-test-data.md#work-in-a-temporary-directory)
to test a workflow. Try this with Git installed.

```python
from engtest import cli, data


def test_track_file():
    """
    Check that Git tracks the named file.
    """
    root = data.tempdir()
    (root / "Buy milk").touch()

    assert cli.run("git", "init", cwd=root).exit_code == 0
    assert cli.run("git", "add", "Buy milk", cwd=root).exit_code == 0
    result = cli.run("git", "ls-files", cwd=root)

    assert result.exit_code == 0
    assert result.stdout == "Buy milk\n"
    assert result.stderr == ""
```

Each call starts a process without a shell. A nonzero exit returns a
`cli.Result` too. Both streams are UTF-8 text with invalid bytes replaced.

Set `timeout` in seconds (default 10, positive and finite). A timeout
stops the process and raises `subprocess.TimeoutExpired`. On POSIX,
Engtest also stops its process group. Launch errors propagate.

## Both helpers

- Pass `stdin="yes\n"` for text input. The default gives immediate EOF.
- Pass `env={"MODE": "test", "TOKEN": None}` to set or remove inherited
  variables for this command only.

The [failure trace](06-run-diagnostics.md) saves the last ten `commands`
in order, with abbreviated arguments, working directory, exit code,
timeout flag and up to 4,096 characters per stream. Temporary directories
are cleaned up as usual. Input and environment settings are omitted from
command records. Check arguments, output, source and application or test locals for secrets
before sharing traces.

## Track an isolated Python script

For [automatic selection](01-select-tests.md), prefer `cli.invoke` when you
can share an interpreter. It uses ordinary in-process coverage. If a
script needs a fresh interpreter, opt in to measuring it with `track_python=True`.

```python
import sys
from pathlib import Path

from engtest import cli, data


def test_help():
    """
    Check the project script in a fresh process.
    """
    script = Path(__file__).parent / "todo.py"
    result = cli.run(sys.executable, script, "--help", cwd=data.tempdir(), track_python=True)

    assert result.exit_code == 0
    assert "usage" in result.stdout.lower()
```

Opt in only if the command depends on project Python code executed on
the main thread and inputs already tracked by the case. Engtest runs the
script via `runpy` with a temporary bytecode cache. Startup is slower and
imports, tracebacks and interpreter state can differ. Use ordinary
`cli.run` for startup tests, native launches, external files or services.
Python audit hooks can miss launches from native code.

Use the current `sys.executable`, a project `.py` file and no interpreter
flags or `env` overrides. A working Engtest collector is required. Leave
`COVERAGE_*` and `PYTHONSAFEPATH` unset. Measurements add lines and branches
to the calling case. A worker audit hook checks for extra launches
anywhere in a CLI case, including inside `cli.invoke`. Ordinary
commands, unsupported launches, detected descendants, nonzero exits,
timeouts and missing measurements keep a CLI case in the next run.
